import Foundation

public struct BetaUpdate: Equatable, Sendable {
    public let version: String?
    public let build: String
    public let installURL: URL
    public let downloadPage: URL
}

public enum BetaUpdateError: Error { case invalidConfiguration, invalidResponse }

public actor BetaUpdateRepository {
    public typealias Fetch = @Sendable (URL) async throws -> Data
    private struct Release: Decodable, Sendable {
        let bundle_identifier: String
        let build_number: String
        let minimum_os_version: String
        let manifest: String
        let ios: Bool?
        let version: String?
        enum CodingKeys: String, CodingKey { case bundle_identifier, build_number, minimum_os_version, manifest, ios, version }
        init(from decoder: Decoder) throws {
            let values = try decoder.container(keyedBy: CodingKeys.self)
            bundle_identifier = try values.decode(String.self, forKey: .bundle_identifier)
            build_number = try values.decode(String.self, forKey: .build_number)
            minimum_os_version = try values.decode(String.self, forKey: .minimum_os_version)
            manifest = try values.decode(String.self, forKey: .manifest)
            ios = try values.decodeIfPresent(Bool.self, forKey: .ios)
            version = try? values.decode(String.self, forKey: .version)
        }
    }
    private let origin: URL
    private let bundleID: String
    private let operatingSystem: [Int]
    private let fetch: Fetch
    private let now: @Sendable () -> Date
    private var release: Release?
    private var checkedAt: Date?
    private var pending: (UUID, Task<Data, Error>)?
    private var observers: [UUID: (String, AsyncStream<BetaUpdate?>.Continuation)] = [:]

    public init(origin: URL, bundleID: String, operatingSystem: OperatingSystemVersion = ProcessInfo.processInfo.operatingSystemVersion,
                now: @escaping @Sendable () -> Date = { Date() }, fetch: @escaping Fetch = BetaUpdateHTTP.fetch) throws {
        guard let parts = URLComponents(url: origin, resolvingAgainstBaseURL: false), parts.scheme == "https",
              parts.host?.isEmpty == false, parts.user == nil, parts.password == nil, parts.query == nil, parts.fragment == nil,
              parts.path.isEmpty || parts.path == "/", !bundleID.isEmpty else { throw BetaUpdateError.invalidConfiguration }
        self.origin = origin
        self.bundleID = bundleID
        self.operatingSystem = [operatingSystem.majorVersion, operatingSystem.minorVersion, operatingSystem.patchVersion]
        self.now = now
        self.fetch = fetch
    }

    static func components(_ value: String) -> [Int]? {
        guard value.range(of: #"\A[0-9]{1,4}(\.[0-9]{1,2}){0,2}\z"#, options: .regularExpression) != nil else { return nil }
        let parts = value.split(separator: ".").compactMap { Int($0) }
        return parts + Array(repeating: 0, count: 3 - parts.count)
    }

    public func current(installedBuild: String) -> BetaUpdate? {
        guard let release, let installed = Self.components(installedBuild), let latest = Self.components(release.build_number),
              installed.lexicographicallyPrecedes(latest), let minimum = Self.components(release.minimum_os_version),
              !operatingSystem.lexicographicallyPrecedes(minimum) else { return nil }
        var install = URLComponents()
        install.scheme = "itms-services"
        install.host = ""
        install.queryItems = [.init(name: "action", value: "download-manifest"), .init(name: "url", value: origin.appendingPathComponent(release.manifest).absoluteString)]
        guard let url = install.url else { return nil }
        let version = release.version.flatMap { $0.isEmpty || $0.count > 32 ? nil : $0 }
        return BetaUpdate(version: version, build: release.build_number, installURL: url, downloadPage: origin)
    }

    public func check(installedBuild: String, fresh: Bool = false) async throws -> BetaUpdate? {
        try Task.checkCancellation()
        guard Self.components(installedBuild) != nil else { throw BetaUpdateError.invalidConfiguration }
        if !fresh, let checkedAt, now().timeIntervalSince(checkedAt) < 3600 { return current(installedBuild: installedBuild) }
        let task: Task<Data, Error>
        let identity: UUID
        if let pending { identity = pending.0; task = pending.1 }
        else {
            let destination = origin.appendingPathComponent("release.json")
            task = Task { try await fetch(destination) }
            identity = UUID()
            pending = (identity, task)
        }
        do {
            let data = try await task.value
            guard data.count <= 16_384, let value = try? JSONDecoder().decode(Release.self, from: data),
                  value.bundle_identifier == bundleID, value.ios != false, Self.components(value.build_number) != nil,
                  Self.components(value.minimum_os_version) != nil,
                  value.manifest.range(of: #"\Amanifest-[a-f0-9]{16}\.plist\z"#, options: .regularExpression) != nil else { throw BetaUpdateError.invalidResponse }
            if pending?.0 == identity {
                release = value
                checkedAt = now()
                pending = nil
                for (_, entry) in observers { entry.1.yield(current(installedBuild: entry.0)) }
            }
            try Task.checkCancellation()
            return current(installedBuild: installedBuild)
        } catch { if pending?.0 == identity { pending = nil }; throw error }
    }

    public func updates(installedBuild: String) -> AsyncStream<BetaUpdate?> {
        let id = UUID()
        return AsyncStream { output in
            observers[id] = (installedBuild, output)
            output.yield(current(installedBuild: installedBuild))
            output.onTermination = { _ in Task { await self.removeObserver(id) } }
        }
    }
    private func removeObserver(_ id: UUID) { observers.removeValue(forKey: id) }
}

public enum BetaUpdateHTTP {
    public static func fetch(_ url: URL) async throws -> Data {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = 10
        configuration.timeoutIntervalForResource = 10
        configuration.httpCookieStorage = nil
        configuration.httpShouldSetCookies = false
        configuration.urlCredentialStorage = nil
        let delegate = RedirectGuard(origin: url)
        let session = URLSession(configuration: configuration, delegate: delegate, delegateQueue: nil)
        defer { session.invalidateAndCancel() }
        var request = URLRequest(url: url)
        request.cachePolicy = .reloadIgnoringLocalCacheData
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        let (bytes, response) = try await session.bytes(for: request)
        guard let http = response as? HTTPURLResponse, http.statusCode == 200, http.url == url,
              http.expectedContentLength <= 16_384 else { throw BetaUpdateError.invalidResponse }
        var data = Data()
        for try await byte in bytes {
            guard data.count < 16_384 else { throw BetaUpdateError.invalidResponse }
            data.append(byte)
        }
        return data
    }
}

private final class RedirectGuard: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    let origin: URL
    init(origin: URL) { self.origin = origin }
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        // Metadata has one canonical path. A redirect is a failed check.
        completionHandler(nil)
    }
}
