import XCTest
@testable import BetaUpdates

private actor Loader {
    var calls = 0
    var payload: Data
    init(_ payload: Data) { self.payload = payload }
    func load(_ url: URL) async -> Data { calls += 1; try? await Task.sleep(nanoseconds: 2_000_000); return payload }
    func set(_ payload: Data) { self.payload = payload }
}
private final class Clock: @unchecked Sendable {
    let lock = NSLock()
    private var value = Date(timeIntervalSince1970: 1000)
    func now() -> Date { lock.lock(); defer { lock.unlock() }; return value }
    func advance() { lock.lock(); value.addTimeInterval(3601); lock.unlock() }
}
final class UpdateTests: XCTestCase, @unchecked Sendable {
    func payload(build: String = "20", minimum: String = "15", bundle: String = "com.example.app", manifest: String = "manifest-0123456789abcdef.plist", ios: Bool = true) -> Data {
        try! JSONSerialization.data(withJSONObject: ["bundle_identifier": bundle, "version":"2.0", "build_number":build,"minimum_os_version":minimum,"manifest":manifest,"ios":ios])
    }
    private func repository(_ loader: Loader, clock: Clock = Clock()) throws -> BetaUpdateRepository {
        try BetaUpdateRepository(origin: URL(string:"https://beta.example")!, bundleID:"com.example.app",
            operatingSystem:.init(majorVersion:18,minorVersion:0,patchVersion:0),now: { clock.now() },fetch: { await loader.load($0) })
    }
    func testNumericComparisonAndManifest() async throws {
        let loader=Loader(payload(build:"20"));let repository=try repository(loader)
        let update=try await repository.check(installedBuild:"9")
        XCTAssertEqual(update?.build,"20")
        XCTAssertEqual(update?.installURL.scheme,"itms-services")
        let parts=URLComponents(url:update!.installURL,resolvingAgainstBaseURL:false)!
        XCTAssertEqual(parts.queryItems?.first(where:{$0.name=="url"})?.value,"https://beta.example/manifest-0123456789abcdef.plist")
        let current=await repository.current(installedBuild:"20")
        XCTAssertNil(current)
    }
    func testHourlyCacheAndFreshManualCheck() async throws {
        let clock=Clock();let loader=Loader(payload());let repository=try repository(loader,clock:clock)
        _ = try await repository.check(installedBuild:"1")
        _ = try await repository.check(installedBuild:"1")
        let first=await loader.calls;XCTAssertEqual(first,1)
        _ = try await repository.check(installedBuild:"1",fresh:true)
        let second=await loader.calls;XCTAssertEqual(second,2)
        clock.advance();_ = try await repository.check(installedBuild:"1")
        let third=await loader.calls;XCTAssertEqual(third,3)
    }
    func testRejectsWrongBundleManifestMacOnlyOversizedAndMalformed() async throws {
        let invalid=[payload(bundle:"com.other.app"),payload(manifest:"https://other.example/file.plist"),payload(ios:false),Data(repeating:32,count:16385),Data("{}".utf8)]
        for data in invalid {
            let repository=try repository(Loader(data))
            do { _ = try await repository.check(installedBuild:"1");XCTFail("Accepted invalid release") } catch { }
        }
    }
    func testConcurrentChecksShareOneRequest() async throws {
        let loader=Loader(payload());let repository=try repository(loader)
        async let first=repository.check(installedBuild:"1")
        async let second=repository.check(installedBuild:"1")
        let values=try await (first,second)
        XCTAssertEqual(values.0,values.1)
        let count=await loader.calls;XCTAssertEqual(count,1)
    }
    func testFreshFailureKeepsLastObservedOfferButThrowsForManualCheck() async throws {
        let loader=Loader(payload());let repository=try repository(loader)
        _ = try await repository.check(installedBuild:"1")
        await loader.set(Data("bad".utf8))
        do { _ = try await repository.check(installedBuild:"1",fresh:true);XCTFail("Fresh failure reported success") } catch { }
        let retained=await repository.current(installedBuild:"1");XCTAssertEqual(retained?.build,"20")
    }
    func testMinimumOSAndInvalidInstalledBuild() async throws {
        let repository=try repository(Loader(payload(minimum:"19")))
        let unavailable=try await repository.check(installedBuild:"1");XCTAssertNil(unavailable)
        do { _ = try await repository.check(installedBuild:"1e2");XCTFail("Invalid installed build") } catch { }
    }
    func testOriginRejectsCredentialsPathsAndInsecureURLs() {
        for url in ["http://beta.example","https://user:pass@beta.example","https://beta.example/path","https://beta.example?token=x"] {
            XCTAssertThrowsError(try BetaUpdateRepository(origin:URL(string:url)!,bundleID:"com.example.app"))
        }
    }
    @MainActor func testSharedWindowClaimsAndLatestAfterWaiting() async throws {
        let loader=Loader(payload());let repository=try repository(loader)
        let session=BetaUpdatePresentationSession();let first=UUID();let next=UUID()
        XCTAssertTrue(session.acquire(first))
        let waiter=Task { await session.acquireWhenAvailable(next) }
        _ = try await repository.check(installedBuild:"1")
        await loader.set(payload(build:"21"));_ = try await repository.check(installedBuild:"1",fresh:true)
        session.release(first)
        let acquired=await waiter.value;XCTAssertTrue(acquired)
        let latest=await repository.current(installedBuild:"1")
        XCTAssertEqual(latest?.build,"21")
        XCTAssertTrue(session.claim(build:"21"));XCTAssertFalse(session.claim(build:"21"))
        XCTAssertTrue(session.claim(build:"22"));session.release(next)
    }
    @MainActor func testWaitingCancellationReleasesNoOtherOwner() async {
        let session=BetaUpdatePresentationSession();let owner=UUID()
        XCTAssertTrue(session.acquire(owner))
        let waiter=Task { await session.acquireWhenAvailable(UUID()) }
        await Task.yield();waiter.cancel()
        let acquired=await waiter.value;XCTAssertFalse(acquired)
        XCTAssertFalse(session.acquire(UUID()));session.release(owner)
        XCTAssertTrue(session.acquire(UUID()))
    }
}
