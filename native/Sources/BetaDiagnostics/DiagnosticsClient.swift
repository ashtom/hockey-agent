import Foundation
import CryptoKit

public enum DiagnosticsError: Error { case invalidConfiguration, invalidReport, oversized, consentRequired }

/// One actor per private directory. Use a separate directory for each application.
public actor DiagnosticsClient {
    public struct Configuration: Sendable {
        public let endpoint: URL
        public let bundleIdentifier: String
        public let directory: URL
        public let developerEnabled: Bool
        public init(endpoint: URL, bundleIdentifier: String, directory: URL, developerEnabled: Bool = false,
                    launchArguments: [String] = ProcessInfo.processInfo.arguments,
                    launchEnvironment: [String: String] = ProcessInfo.processInfo.environment) throws {
            guard endpoint.scheme == "https", endpoint.host != nil, endpoint.user == nil,
                  endpoint.password == nil, endpoint.query == nil, endpoint.fragment == nil,
                  !bundleIdentifier.isEmpty, directory.isFileURL else { throw DiagnosticsError.invalidConfiguration }
            self.endpoint = endpoint; self.bundleIdentifier = bundleIdentifier
            self.directory = directory; self.developerEnabled = developerEnabled && DiagnosticsLaunchPolicy.allows(arguments: launchArguments, environment: launchEnvironment)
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
        var unexpectedAnswers: Int = 0
        var attempts: Int = 0
        var nextAttempt: Date = .distantPast
    }
    private let configuration: Configuration
    private let deliver: Delivery
    private let now: @Sendable () -> Date
    private var consent = false
    private var fullLocalCaptureConsent = false
    private var draining = false
    private var consentGeneration = 0
    public static let maximumReportBytes = 2 * 1024 * 1024
    public static let maximumQueuedReports = 50
    public static let maximumQueuedBytes = 8 * 1024 * 1024

    public init(configuration: Configuration, delivery: @escaping Delivery = DiagnosticsClient.send,
                now: @escaping @Sendable () -> Date = { Date() }) {
        self.configuration = configuration; self.deliver = delivery; self.now = now
    }
    /// Consent deliberately starts off on every launch. Restore the user's own saved choice here.
    public func setConsent(_ enabled: Bool) throws {
        consentGeneration += 1
        consent = enabled && configuration.developerEnabled
        if !consent { fullLocalCaptureConsent = false; try clearQueue(); try purgeOriginalReports() }
    }
    public var isEnabled: Bool { consent && configuration.developerEnabled }

    /// Accepts minimized MetricKit crash, hang, CPU, disk-write and launch diagnostics. No logs, accounts or custom attachments.
    public func ingestMetricKit(_ data: Data) throws {
        guard isEnabled else { return }
        let report = try minimized(data)
        try prepareDirectory()
        if fullLocalCaptureConsent { try saveOriginal(data) }
        let name = Self.digest(report) + ".json"
        let url = configuration.directory.appendingPathComponent(name)
        guard !FileManager.default.fileExists(atPath: url.path), terminalRecords()[name] == nil else { return }
        try JSONEncoder().encode(Entry(report: report)).write(to: url, options: .atomic)
        try restrictFile(url)
        var files = try reportFiles()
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
                    recordTerminal(file)
                    continue
                }
                if [400, 401, 403, 404, 410, 413, 422].contains(response.status) {
                    recordTerminal(file)
                    continue
                }
                if response.status != 409 && response.status != 429 && !(500..<600).contains(response.status) { entry.unexpectedAnswers += 1 }
            } catch { }
            guard isEnabled, generation == consentGeneration, !Task.isCancelled else { return }
            entry.attempts = min(1000, entry.attempts + 1)
            // Stop retrying an incompatible service forever; the private queue remains bounded.
            if entry.unexpectedAnswers >= 3 { recordTerminal(file); continue }
            entry.nextAttempt = now().addingTimeInterval(min(86400, 60 * pow(2, Double(min(11, entry.attempts - 1)))))
            try? JSONEncoder().encode(entry).write(to: file, options: .atomic)
            try? restrictFile(file)
            return
        }
    }
    public func pendingReportCount() throws -> Int { try queuedFiles().count }
    public func clearQueue() throws {
        for file in try reportFiles() { try FileManager.default.removeItem(at: file) }
        let records = configuration.directory.appendingPathComponent("receipts.json")
        if FileManager.default.fileExists(atPath: records.path) { try FileManager.default.removeItem(at: records) }
    }
    /// Full MetricKit payloads can contain additional identifying system metadata. Opt in separately.
    public func setFullLocalCaptureConsent(_ enabled: Bool) throws {
        fullLocalCaptureConsent = enabled && isEnabled
        if !fullLocalCaptureConsent { try purgeOriginalReports() }
    }
    public var originalReportsDirectory: URL { configuration.directory.appendingPathComponent("originals", isDirectory: true) }
    public func purgeOriginalReports() throws {
        let directory = originalReportsDirectory
        if FileManager.default.fileExists(atPath: directory.path) { try FileManager.default.removeItem(at: directory) }
    }
    public func exportOriginalReports(to destination: URL) throws {
        guard isEnabled, fullLocalCaptureConsent else { throw DiagnosticsError.consentRequired }
        try FileManager.default.createDirectory(at: destination, withIntermediateDirectories: true)
        for file in try originalFiles() {
            let output = destination.appendingPathComponent(file.lastPathComponent)
            guard !FileManager.default.fileExists(atPath: output.path) else { continue }
            try FileManager.default.copyItem(at: file, to: output); try restrictFile(output)
        }
    }
    private func originalFiles() throws -> [URL] {
        guard FileManager.default.fileExists(atPath: originalReportsDirectory.path) else { return [] }
        return try FileManager.default.contentsOfDirectory(at: originalReportsDirectory, includingPropertiesForKeys: [.creationDateKey])
            .filter { $0.pathExtension == "json" && $0.lastPathComponent.count == 69 }
            .sorted { ((try? $0.resourceValues(forKeys: [.creationDateKey]).creationDate) ?? .distantPast) < ((try? $1.resourceValues(forKeys: [.creationDateKey]).creationDate) ?? .distantPast) }
    }
    private func saveOriginal(_ data: Data) throws {
        try FileManager.default.createDirectory(at: originalReportsDirectory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        let file = originalReportsDirectory.appendingPathComponent(Self.digest(data) + ".json")
        if !FileManager.default.fileExists(atPath: file.path) {
            try data.write(to: file, options: .atomic); try restrictFile(file)
        }
        var files = try originalFiles()
        var size = try files.reduce(0) { $0 + (try Data(contentsOf: $1).count) }
        while files.count > Self.maximumQueuedReports || size > Self.maximumQueuedBytes {
            let oldest = files.removeFirst(); size -= try Data(contentsOf: oldest).count
            try FileManager.default.removeItem(at: oldest)
        }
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
    /// Explicit local export for a user-initiated diagnostics share. Never exports upload bookkeeping.
    public func exportReports(to directory: URL) throws {
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        for file in try reportFiles() {
            let entry = try JSONDecoder().decode(Entry.self, from: Data(contentsOf: file))
            let output = directory.appendingPathComponent(file.lastPathComponent)
            guard !FileManager.default.fileExists(atPath: output.path) else { continue }
            try entry.report.write(to: output, options: .atomic)
            try restrictFile(output)
        }
    }
    private func queuedFiles() throws -> [URL] {
        let records = terminalRecords()
        return try reportFiles().filter { records[$0.lastPathComponent] == nil }
    }
    private func reportFiles() throws -> [URL] {
        guard FileManager.default.fileExists(atPath: configuration.directory.path) else { return [] }
        return try FileManager.default.contentsOfDirectory(at: configuration.directory,
            includingPropertiesForKeys: [.creationDateKey]).filter { $0.pathExtension == "json" && $0.lastPathComponent.count == 69 }
            .sorted { ((try? $0.resourceValues(forKeys: [.creationDateKey]).creationDate) ?? .distantPast) < ((try? $1.resourceValues(forKeys: [.creationDateKey]).creationDate) ?? .distantPast) }
    }
    public struct ReportSummary: Sendable {
        public let id: String
        public let periodEnd: String
        public let kinds: [String]
        public let build: String
        /// True for accepted, permanently rejected or abandoned contract responses.
        public let deliveryFinished: Bool
    }
    /// Metadata for a local diagnostics list. Raw reports are shared only through explicit export.
    public func reportSummaries() throws -> [ReportSummary] {
        let records = terminalRecords()
        return try reportFiles().map { file in
            let entry = try JSONDecoder().decode(Entry.self, from: Data(contentsOf: file))
            let object = try JSONSerialization.jsonObject(with: entry.report) as? [String: Any] ?? [:]
            let kinds = Self.diagnosticKinds.filter { object[$0] != nil }
            let first = kinds.first.flatMap { (object[$0] as? [[String: Any]])?.first }
            let metadata = first?["diagnosticMetaData"] as? [String: Any]
            return ReportSummary(id: file.deletingPathExtension().lastPathComponent,
                periodEnd: object["timeStampEnd"] as? String ?? "", kinds: kinds,
                build: metadata?["appBuildVersion"] as? String ?? "", deliveryFinished: records[file.lastPathComponent] != nil)
        }
    }
    private func terminalRecords() -> [String: Date] {
        guard let data = try? Data(contentsOf: configuration.directory.appendingPathComponent("receipts.json")),
              let value = try? JSONDecoder().decode([String: Date].self, from: data) else { return [:] }
        return value
    }
    private func recordTerminal(_ file: URL) {
        var records = terminalRecords(); records[file.lastPathComponent] = now()
        let latest = records.sorted { $0.value > $1.value }.prefix(50)
        let url = configuration.directory.appendingPathComponent("receipts.json")
        if let data = try? JSONEncoder().encode(Dictionary(uniqueKeysWithValues: latest.map { ($0.key, $0.value) })) {
            try? data.write(to: url, options: .atomic); try? restrictFile(url)
        }
    }
    public static let diagnosticKinds = ["crashDiagnostics", "hangDiagnostics", "cpuExceptionDiagnostics", "diskWriteExceptionDiagnostics", "appLaunchDiagnostics"]
    private func minimized(_ data: Data) throws -> Data {
        guard data.count <= Self.maximumReportBytes else { throw DiagnosticsError.oversized }
        guard let wire = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              let end = wire["timeStampEnd"] as? String else { throw DiagnosticsError.invalidReport }
        var output: [String: Any] = ["timeStampEnd": end]
        var build: String?
        var count = 0
        for kind in Self.diagnosticKinds {
            guard let entries = wire[kind] as? [[String: Any]], !entries.isEmpty else { continue }
            count += entries.count
            guard count <= 200 else { throw DiagnosticsError.invalidReport }
            var result: [[String: Any]] = []
            for entry in entries {
                guard let metadata = entry["diagnosticMetaData"] as? [String: Any],
                      let version = metadata["appBuildVersion"] as? String,
                      version.range(of: #"^[0-9]{1,4}(\.[0-9]{1,2}){0,2}$"#, options: .regularExpression) != nil,
                      let tree = entry["callStackTree"] as? [String: Any], tree["callStacks"] is [[String: Any]] else { throw DiagnosticsError.invalidReport }
                if let identifier = metadata["bundleIdentifier"] {
                    guard identifier as? String == configuration.bundleIdentifier else { throw DiagnosticsError.invalidReport }
                }
                if let build, build != version { throw DiagnosticsError.invalidReport }; build = version
                var keptMetadata: [String: Any] = ["appBuildVersion": version, "bundleIdentifier": configuration.bundleIdentifier]
                for key in ["appVersion", "osVersion", "exceptionType", "exceptionCode", "signal"] {
                    if let scalar = metadata[key] as? NSNumber { keptMetadata[key] = scalar }
                    else if let text = metadata[key] as? String, text.utf8.count <= 200 { keptMetadata[key] = text }
                }
                var kept: [String: Any] = ["diagnosticMetaData": keptMetadata, "callStackTree": sanitize(tree)]
                for key in ["hangDuration", "totalCPUTime", "totalSampledTime", "writesCaused", "launchDuration"] {
                    if let scalar = entry[key] as? NSNumber { kept[key] = scalar }
                    else if let text = entry[key] as? String, text.utf8.count <= 100 { kept[key] = text }
                }
                result.append(kept)
            }
            output[kind] = result
        }
        guard count > 0 else { throw DiagnosticsError.invalidReport }
        return try JSONSerialization.data(withJSONObject: output, options: [.sortedKeys])
    }
    private func sanitize(_ value: Any) -> Any {
        let allowed: Set<String> = ["callStacks", "callStackRootFrames", "subFrames", "threadAttributed", "binaryUUID", "binaryName", "offsetIntoBinaryTextSegment", "address", "sampleCount"]
        if let object = value as? [String: Any] {
            var kept = object.filter { allowed.contains($0.key) }.mapValues(sanitize)
            if let name = kept["binaryName"] as? String { kept["binaryName"] = URL(fileURLWithPath: name).lastPathComponent }
            return kept
        }
        if let array = value as? [Any] { return array.map(sanitize) }
        return value
    }
    private static func digest(_ data: Data) -> String { SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined() }
    /// Uses an ephemeral credential-free session and refuses redirects before any redirected request.
    public static func send(_ endpoint: URL, _ report: Data) async throws -> Response {
        let delegate = NoRedirect()
        let configuration = URLSessionConfiguration.ephemeral
        configuration.httpShouldSetCookies = false; configuration.httpCookieStorage = nil
        configuration.urlCredentialStorage = nil; configuration.urlCache = nil
        let session = URLSession(configuration: configuration, delegate: delegate, delegateQueue: nil)
        defer { session.invalidateAndCancel() }
        var request = URLRequest(url: endpoint); request.httpMethod = "POST"; request.httpBody = report
        request.setValue("application/json", forHTTPHeaderField: "Content-Type"); request.timeoutInterval = 30
        let (stream, response) = try await session.bytes(for: request)
        var body = Data()
        for try await byte in stream {
            guard body.count < 4096 else { throw DiagnosticsError.oversized }
            body.append(byte)
        }
        guard let http = response as? HTTPURLResponse else { throw DiagnosticsError.invalidReport }
        return Response(status: http.statusCode, body: body)
    }
}
private final class NoRedirect: NSObject, URLSessionTaskDelegate, Sendable {
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping @Sendable (URLRequest?) -> Void) { completionHandler(nil) }
}

/// Production delivery exclusions from the original client, independent of user consent.
public enum DiagnosticsLaunchPolicy {
    public static func allows(arguments: [String], environment: [String: String]) -> Bool {
        #if LOCAL_TESTING || TEST_NETWORK_ISOLATION
        return false
        #else
        return !arguments.contains(where: { $0.hasPrefix("--uitesting") || $0 == "--demo" }) && environment["XCTestConfigurationFilePath"] == nil
        #endif
    }
}
