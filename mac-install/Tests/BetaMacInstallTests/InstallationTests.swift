import XCTest
@testable import BetaMacInstall
final class InstallationTests: XCTestCase {
    private func fixture() throws -> (URL, URL, URL) {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let source = root.appendingPathComponent("Download/Fixture.app")
        let apps = root.appendingPathComponent("Applications")
        try FileManager.default.createDirectory(at: source.appendingPathComponent("Contents"), withIntermediateDirectories: true)
        try FileManager.default.createDirectory(at: apps, withIntermediateDirectories: true)
        let plist: [String: String] = ["CFBundleIdentifier": "test.fixture", "CFBundleName": "Fixture", "CFBundlePackageType": "APPL"]
        try PropertyListSerialization.data(fromPropertyList: plist, format: .xml, options: 0).write(to: source.appendingPathComponent("Contents/Info.plist"))
        addTeardownBlock { try? FileManager.default.removeItem(at: root) }
        return (root, source, apps)
    }
    private let identity = ApplicationInstaller.Identity(identifier: "test.fixture", team: "TESTTEAM", codeHash: Data([1]))
    func testFreshDestinationPreflightDoesNotModifyFixture() throws {
        let (_, source, apps) = try fixture()
        let installer = ApplicationInstaller(verify: { _ in self.identity })
        try installer.validate(source: source, applications: [apps])
        XCTAssertTrue(FileManager.default.fileExists(atPath: source.path))
        XCTAssertFalse(FileManager.default.fileExists(atPath: apps.appendingPathComponent("Fixture.app").path))
    }
    func testExistingSameTeamAndIdentityCanReachUpstreamConsent() throws {
        let (_, source, apps) = try fixture()
        let destination = apps.appendingPathComponent("Fixture.app")
        try FileManager.default.copyItem(at: source, to: destination)
        try ApplicationInstaller(verify: { _ in self.identity }).validate(source: source, applications: [apps])
        XCTAssertTrue(FileManager.default.fileExists(atPath: destination.path))
    }
    func testExistingUnrelatedDestinationRefusedWithoutReplacement() throws {
        let (_, source, apps) = try fixture()
        let destination = apps.appendingPathComponent("Fixture.app")
        try FileManager.default.copyItem(at: source, to: destination)
        let marker = destination.appendingPathComponent("keep.txt"); try Data("keep".utf8).write(to: marker)
        let installer = ApplicationInstaller(verify: { url in
            url == source ? self.identity : .init(identifier: "other.app", team: "OTHER", codeHash: Data([2]))
        })
        XCTAssertThrowsError(try installer.validate(source: source, applications: [apps]))
        XCTAssertEqual(try String(contentsOf: marker, encoding: .utf8), "keep")
    }
    func testUnsignedSourceRefused() throws {
        let (_, source, apps) = try fixture()
        XCTAssertThrowsError(try ApplicationInstaller().validate(source: source, applications: [apps]))
    }
    func testDebugLaunchNeverShowsInstaller() async {
        let allowed = await MoveToApplications.productionLaunchAllowed
        XCTAssertFalse(allowed)
    }
}
