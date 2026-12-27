import Foundation
import CryptoKit

public enum DiagnosticsError: Error { case invalidConfiguration, invalidReport, oversized }

/// One actor per private directory. Use a separate directory for each application.
public actor DiagnosticsClient {
    public struct Configuration: Sendable {
        public let endpoint: URL
        public let bundleIdentifier: String
        public let directory: URL
        public let developerEnabled: Bool
        public init(endpoint: URL, bundleIdentifier: String, directory: URL, developerEnabled: Bool = false) throws {
            guard endpoint.scheme == "https", endpoint.host != nil, endpoint.user == nil,
                  endpoint.password == nil, endpoint.query == nil, endpoint.fragment == nil,
                  !bundleIdentifier.isEmpty, directory.isFileURL else { throw DiagnosticsError.invalidConfiguration }
            self.endpoint = endpoint; self.bundleIdentifier = bundleIdentifier
            self.directory = directory; self.developerEnabled = developerEnabled
        }
    }
    public struct Response: Sendable {
        public let status: Int
        public let body: Data
        public init(status: Int, body: Data) { self.status = status; self.body = body }
    }
    public typealias Delivery = @Sendable (URL, Data) async throws -> Response
    private struct Entry: Codable {
        let report: Data
        var attempts: Int = 0
        var nextAttempt: Date = .distantPast
    }
    private let configuration: Configuration
    private let deliver: Delivery
    private let now: @Sendable () -> Date
    private var consent = false
    private var draining = false
    private var consentGeneration = 0
    public static let maximumReportBytes = 2 * 1024 * 1024
    public static let maximumQueuedReports = 20
    public static let maximumQueuedBytes = 8 * 1024 * 1024

    public init(configuration: Configuration, delivery: @escaping Delivery = DiagnosticsClient.send,
                now: @escaping @Sendable () -> Date = { Date() }) {
        self.configuration = configuration; self.deliver = delivery; self.now = now
    }
    /// Consent deliberately starts off on every launch. Restore the user's own saved choice here.
    public func setConsent(_ enabled: Bool) throws {
        consentGeneration += 1
        consent = enabled && configuration.developerEnabled
        if !consent { try clearQueue() }
    }
    public var isEnabled: Bool { consent && configuration.developerEnabled }

    /// Accepts only minimized MetricKit crash diagnostics. No logs, accounts or custom attachments.
    public func ingestMetricKit(_ data: Data) throws {
        guard isEnabled else { return }
        let report = try minimized(data)
        try prepareDirectory()
        let name = Self.digest(report) + ".json"
        let url = configuration.directory.appendingPathComponent(name)
        guard !FileManager.default.fileExists(atPath: url.path) else { return }
        try JSONEncoder().encode(Entry(report: report)).write(to: url, options: .atomic)
        try restrictFile(url)
        var files = try queuedFiles()
        var bytes = try files.reduce(0) { total, url in total + (try Data(contentsOf: url).count) }
        while files.count > Self.maximumQueuedReports || bytes > Self.maximumQueuedBytes {
            let oldest = files.removeFirst(); bytes -= try Data(contentsOf: oldest).count
            try FileManager.default.removeItem(at: oldest)
        }
    }
    /// Call at launch, foreground return, and network recovery. Persisted backoff survives relaunch.
    /// A concurrent wake is coalesced. Transient errors retain the report for a later wake.
    public func flush() async {
        guard isEnabled, !draining else { return }
        draining = true
        defer { draining = false }
        let generation = consentGeneration
        guard let files = try? queuedFiles() else { return }
        for file in files {
            guard isEnabled, generation == consentGeneration, !Task.isCancelled else { return }
            guard let raw = try? Data(contentsOf: file), var entry = try? JSONDecoder().decode(Entry.self, from: raw) else {
                try? FileManager.default.removeItem(at: file); continue
            }
            guard now() >= entry.nextAttempt else { continue }
            do {
                let response = try await deliver(configuration.endpoint, entry.report)
                guard isEnabled, generation == consentGeneration else { return }
                let receipt = try? JSONSerialization.jsonObject(with: response.body) as? [String: String]
                if (200..<300).contains(response.status), receipt?["id"] == Self.digest(entry.report) {
                    try? FileManager.default.removeItem(at: file); continue
                }
                if [400, 401, 403, 404, 410, 413, 422].contains(response.status) {
                    try? FileManager.default.removeItem(at: file); continue
                }
            } catch { }
            guard isEnabled, generation == consentGeneration, !Task.isCancelled else { return }
            entry.attempts += 1
            // Stop retrying an incompatible service forever; the private queue remains bounded.
            if entry.attempts >= 10 { try? FileManager.default.removeItem(at: file); continue }
            entry.nextAttempt = now().addingTimeInterval(min(86400, 60 * pow(2, Double(entry.attempts - 1))))
            try? JSONEncoder().encode(entry).write(to: file, options: .atomic)
            try? restrictFile(file)
            return
        }
    }
    public func pendingReportCount() throws -> Int { try queuedFiles().count }
    public func clearQueue() throws {
        for file in try queuedFiles() { try FileManager.default.removeItem(at: file) }
    }
    private func prepareDirectory() throws {
        try FileManager.default.createDirectory(at: configuration.directory, withIntermediateDirectories: true,
                                               attributes: [.posixPermissions: 0o700])
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: configuration.directory.path)
        var values = URLResourceValues(); values.isExcludedFromBackup = true
        var directory = configuration.directory; try directory.setResourceValues(values)
    }
    private func restrictFile(_ url: URL) throws {
        var attributes: [FileAttributeKey: Any] = [.posixPermissions: 0o600]
        #if os(iOS)
        attributes[.protectionKey] = FileProtectionType.completeUntilFirstUserAuthentication
        #endif
        try FileManager.default.setAttributes(attributes, ofItemAtPath: url.path)
    }
    private func queuedFiles() throws -> [URL] {
        guard FileManager.default.fileExists(atPath: configuration.directory.path) else { return [] }
        return try FileManager.default.contentsOfDirectory(at: configuration.directory,
            includingPropertiesForKeys: [.creationDateKey]).filter { $0.pathExtension == "json" && $0.lastPathComponent.count == 69 }
            .sorted { ((try? $0.resourceValues(forKeys: [.creationDateKey]).creationDate) ?? .distantPast) < ((try? $1.resourceValues(forKeys: [.creationDateKey]).creationDate) ?? .distantPast) }
    }
    private func minimized(_ data: Data) throws -> Data {
        guard data.count <= Self.maximumReportBytes else { throw DiagnosticsError.oversized }
        guard let wire = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              let end = wire["timeStampEnd"] as? String,
              let crashes = wire["crashDiagnostics"] as? [[String: Any]], !crashes.isEmpty, crashes.count <= 200 else { throw DiagnosticsError.invalidReport }
        var result: [[String: Any]] = []
        var build: String?
        for crash in crashes {
            guard let metadata = crash["diagnosticMetaData"] as? [String: Any],
                  let version = metadata["appBuildVersion"] as? String,
                  version.range(of: #"^[0-9]{1,4}(\.[0-9]{1,2}){0,2}$"#, options: .regularExpression) != nil,
                  let tree = crash["callStackTree"] as? [String: Any], tree["callStacks"] is [[String: Any]] else { throw DiagnosticsError.invalidReport }
            if let identifier = metadata["bundleIdentifier"] {
                guard identifier as? String == configuration.bundleIdentifier else { throw DiagnosticsError.invalidReport }
            }
            if let build, build != version { throw DiagnosticsError.invalidReport }; build = version
            // Keep symbolication fields only. Discard custom metadata and all other diagnostic kinds.
            result.append(["diagnosticMetaData": ["appBuildVersion": version, "bundleIdentifier": configuration.bundleIdentifier],
                           "callStackTree": sanitize(tree)])
        }
        return try JSONSerialization.data(withJSONObject: ["timeStampEnd": end, "crashDiagnostics": result], options: [.sortedKeys])
    }
    private func sanitize(_ value: Any) -> Any {
        let allowed: Set<String> = ["callStacks", "callStackRootFrames", "subFrames", "threadAttributed", "binaryUUID", "binaryName", "offsetIntoBinaryTextSegment", "address", "sampleCount"]
        if let object = value as? [String: Any] { return object.filter { allowed.contains($0.key) }.mapValues(sanitize) }
        if let array = value as? [Any] { return array.map(sanitize) }
        return value
    }
    private static func digest(_ data: Data) -> String { SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined() }
    /// Uses an ephemeral credential-free session and refuses redirects before any redirected request.
    public static func send(_ endpoint: URL, _ report: Data) async throws -> Response {
        let delegate = NoRedirect()
        let session = URLSession(configuration: .ephemeral, delegate: delegate, delegateQueue: nil)
        defer { session.invalidateAndCancel() }
        var request = URLRequest(url: endpoint); request.httpMethod = "POST"; request.httpBody = report
        request.setValue("application/json", forHTTPHeaderField: "Content-Type"); request.timeoutInterval = 30
        let (body, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else { throw DiagnosticsError.invalidReport }
        return Response(status: http.statusCode, body: body)
    }
}
private final class NoRedirect: NSObject, URLSessionTaskDelegate, Sendable {
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping @Sendable (URLRequest?) -> Void) { completionHandler(nil) }
}
