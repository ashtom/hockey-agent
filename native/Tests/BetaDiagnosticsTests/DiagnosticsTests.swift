import XCTest
import CryptoKit
@testable import BetaDiagnostics

private actor Receiver {
    var reports: [Data] = []
    var status = 200
    func setStatus(_ value: Int) { status = value }
    func send(_ endpoint: URL, _ report: Data) -> DiagnosticsClient.Response {
        reports.append(report)
        let digest = SHA256.hash(data: report).map { String(format: "%02x", $0) }.joined()
        return .init(status: status, body: Data("{\"id\":\"\(digest)\"}".utf8))
    }
    var count: Int { reports.count }
    var firstReport: Data? { reports.first }
}
final class DiagnosticsTests: XCTestCase {
    private let report = Data(#"{"timeStampEnd":"2026-01-01T00:00:00Z","userEmail":"remove@example.invalid","crashDiagnostics":[{"diagnosticMetaData":{"appBuildVersion":"3","bundleIdentifier":"test.app","deviceType":"private"},"callStackTree":{"callStacks":[{"threadAttributed":true,"callStackRootFrames":[{"binaryUUID":"1234","binaryName":"Test","offsetIntoBinaryTextSegment":42,"private":"remove"}]}]}}]}"#.utf8)
    private func client(_ receiver: Receiver, enabled: Bool = true, directory: URL? = nil) throws -> DiagnosticsClient {
        let directory = directory ?? FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        addTeardownBlock { try? FileManager.default.removeItem(at: directory) }
        let config = try DiagnosticsClient.Configuration(endpoint: URL(string: "https://test.invalid/api/diagnostics")!, bundleIdentifier: "test.app", directory: directory, developerEnabled: enabled, launchArguments: [], launchEnvironment: [:])
        return DiagnosticsClient(configuration: config, delivery: { await receiver.send($0, $1) })
    }
    func testConsentAndDeveloperGate() async throws {
        let receiver = Receiver(); let client = try client(receiver)
        try await client.ingestMetricKit(report)
        let initial = try await client.pendingReportCount(); XCTAssertEqual(initial, 0)
        let disabled = try self.client(receiver, enabled: false); try await disabled.setConsent(true)
        try await disabled.ingestMetricKit(report)
        let count = try await disabled.pendingReportCount(); XCTAssertEqual(count, 0)
    }
    func testQueueDeduplicatesAndReceiptFinishesDelivery() async throws {
        let receiver = Receiver(); let client = try client(receiver); try await client.setConsent(true)
        try await client.ingestMetricKit(report); try await client.ingestMetricKit(report)
        let queued = try await client.pendingReportCount(); XCTAssertEqual(queued, 1)
        await client.flush(); let count = try await client.pendingReportCount(); XCTAssertEqual(count, 0)
        let delivered = await receiver.count; XCTAssertEqual(delivered, 1)
    }
    func testTransientFailureBackoffAndRevocation() async throws {
        let receiver = Receiver(); await receiver.setStatus(503)
        let client = try client(receiver); try await client.setConsent(true); try await client.ingestMetricKit(report)
        await client.flush(); await client.flush()
        let count = await receiver.count; XCTAssertEqual(count, 1)
        let queued = try await client.pendingReportCount(); XCTAssertEqual(queued, 1)
        try await client.setConsent(false); let removed = try await client.pendingReportCount(); XCTAssertEqual(removed, 0)
    }
    func testPermanentRejectionIsTerminal() async throws {
        let receiver = Receiver(); await receiver.setStatus(403); let client = try client(receiver)
        try await client.setConsent(true); try await client.ingestMetricKit(report); await client.flush()
        let count = try await client.pendingReportCount(); XCTAssertEqual(count, 0)
    }
    func testInvalidBundleAndOversizedAreRejected() async throws {
        let client = try client(Receiver()); try await client.setConsent(true)
        do { try await client.ingestMetricKit(Data(repeating: 1, count: DiagnosticsClient.maximumReportBytes + 1)); XCTFail() } catch DiagnosticsError.oversized { }
        do { try await client.ingestMetricKit(Data(String(decoding: report, as: UTF8.self).replacingOccurrences(of: "test.app", with: "other.app").utf8)); XCTFail() } catch DiagnosticsError.invalidReport { }
    }
    func testMinimizationAndPrivateStorage() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let receiver = Receiver(); let client = try client(receiver, directory: directory)
        try await client.setConsent(true); try await client.ingestMetricKit(report)
        let files = try FileManager.default.contentsOfDirectory(at: directory, includingPropertiesForKeys: nil)
        let envelope = try JSONSerialization.jsonObject(with: Data(contentsOf: files[0])) as! [String: Any]
        let stored = Data(base64Encoded: envelope["report"] as! String)!
        XCTAssertFalse(String(decoding: stored, as: UTF8.self).contains("remove"))
        XCTAssertFalse(String(decoding: stored, as: UTF8.self).contains("deviceType"))
        let mode = try FileManager.default.attributesOfItem(atPath: files[0].path)[.posixPermissions] as! NSNumber
        XCTAssertEqual(mode.intValue, 0o600)
    }
    func testRetrySurvivesRelaunchAndThenSucceeds() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        addTeardownBlock { try? FileManager.default.removeItem(at: directory) }
        let receiver = Receiver(); await receiver.setStatus(503)
        let config = try DiagnosticsClient.Configuration(endpoint: URL(string: "https://test.invalid/api/diagnostics")!, bundleIdentifier: "test.app", directory: directory, developerEnabled: true, launchArguments: [], launchEnvironment: [:])
        let first = DiagnosticsClient(configuration: config, delivery: { await receiver.send($0, $1) }, now: { Date(timeIntervalSince1970: 1000) })
        try await first.setConsent(true); try await first.ingestMetricKit(report); await first.flush()
        let second = DiagnosticsClient(configuration: config, delivery: { await receiver.send($0, $1) }, now: { Date(timeIntervalSince1970: 1120) })
        await second.flush()
        let beforeConsent = await receiver.count; XCTAssertEqual(beforeConsent, 1)
        await receiver.setStatus(200); try await second.setConsent(true); await second.flush()
        let pending = try await second.pendingReportCount(); XCTAssertEqual(pending, 0)
        let sent = await receiver.count; XCTAssertEqual(sent, 2)
    }
    func testQueueIsBounded() async throws {
        let client = try client(Receiver()); try await client.setConsent(true)
        for index in 0..<55 {
            let value = String(decoding: report, as: UTF8.self).replacingOccurrences(of: "2026-01-01T00:00:00Z", with: "2026-01-01T00:00:\(String(format: "%02d", index))Z")
            try await client.ingestMetricKit(Data(value.utf8))
        }
        let count = try await client.pendingReportCount(); XCTAssertEqual(count, 50)
    }

    func testSharedActualSiteReceipt() async throws {
        struct Fixture: Decodable, Sendable { let requestUTF8: String; let status: Int; let responseUTF8: String }
        let url = Bundle.module.url(forResource: "diagnostics-receipt", withExtension: "json", subdirectory: "Fixtures")!
        let fixture = try JSONDecoder().decode(Fixture.self, from: Data(contentsOf: url))
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        addTeardownBlock { try? FileManager.default.removeItem(at: directory) }
        let config = try DiagnosticsClient.Configuration(endpoint: URL(string: "https://test.invalid/api/diagnostics")!, bundleIdentifier: "test.app", directory: directory, developerEnabled: true, launchArguments: [], launchEnvironment: [:])
        let client = DiagnosticsClient(configuration: config, delivery: { _, bytes in
            XCTAssertEqual(bytes, Data(fixture.requestUTF8.utf8))
            return .init(status: fixture.status, body: Data(fixture.responseUTF8.utf8))
        })
        try await client.setConsent(true)
        try await client.ingestMetricKit(Data(fixture.requestUTF8.utf8)); await client.flush()
        let count = try await client.pendingReportCount(); XCTAssertEqual(count, 0)
    }
    func testMismatchedReceiptRetainsReport() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        addTeardownBlock { try? FileManager.default.removeItem(at: directory) }
        let config = try DiagnosticsClient.Configuration(endpoint: URL(string: "https://test.invalid/api/diagnostics")!, bundleIdentifier: "test.app", directory: directory, developerEnabled: true, launchArguments: [], launchEnvironment: [:])
        let client = DiagnosticsClient(configuration: config, delivery: { _, _ in .init(status: 201, body: Data(#"{"id":"wrong"}"#.utf8)) })
        try await client.setConsent(true); try await client.ingestMetricKit(report); await client.flush()
        let count = try await client.pendingReportCount(); XCTAssertEqual(count, 1)
    }

    func testEveryOriginalDiagnosticKindIsDelivered() async throws {
        for kind in DiagnosticsClient.diagnosticKinds {
            let receiver = Receiver(); let client = try client(receiver); try await client.setConsent(true)
            let bytes = Data(String(decoding: report, as: UTF8.self).replacingOccurrences(of: "crashDiagnostics", with: kind).utf8)
            try await client.ingestMetricKit(bytes); await client.flush()
            let count = await receiver.count; XCTAssertEqual(count, 1, kind)
        }
    }
    func testLaunchPolicyExcludesHarnessAndDemo() {
        XCTAssertFalse(DiagnosticsLaunchPolicy.allows(arguments: ["app", "--demo"], environment: [:]))
        XCTAssertFalse(DiagnosticsLaunchPolicy.allows(arguments: ["app", "--uitesting-fixture"], environment: [:]))
        XCTAssertFalse(DiagnosticsLaunchPolicy.allows(arguments: ["app"], environment: ["XCTestConfigurationFilePath": "fixture"]))
        XCTAssertTrue(DiagnosticsLaunchPolicy.allows(arguments: ["app"], environment: [:]))
    }
    func testAcceptedReportIsNotResentWhenMetricKitRedelivers() async throws {
        let receiver = Receiver(); let client = try client(receiver); try await client.setConsent(true)
        try await client.ingestMetricKit(report); await client.flush()
        try await client.ingestMetricKit(report); await client.flush()
        let count = await receiver.count; XCTAssertEqual(count, 1)
    }

    func testAcceptedReportsRemainExportableWithoutBookkeeping() async throws {
        let receiver = Receiver(); let client = try client(receiver); try await client.setConsent(true)
        try await client.ingestMetricKit(report); await client.flush()
        let destination = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        addTeardownBlock { try? FileManager.default.removeItem(at: destination) }
        try await client.exportReports(to: destination)
        let files = try FileManager.default.contentsOfDirectory(at: destination, includingPropertiesForKeys: nil)
        XCTAssertEqual(files.count, 1)
        let object = try JSONSerialization.jsonObject(with: Data(contentsOf: files[0])) as! [String: Any]
        XCTAssertNotNil(object["crashDiagnostics"])
        XCTAssertNil(object["report"])
        XCTAssertNil(object["attempts"])
    }

    func testLocalSummaryAndBinaryPathMinimization() async throws {
        let receiver = Receiver(); let client = try client(receiver); try await client.setConsent(true)
        let input = Data(String(decoding: report, as: UTF8.self).replacingOccurrences(of: "\"binaryName\":\"Test\"", with: "\"binaryName\":\"/Users/private-person/Test\"").utf8)
        try await client.ingestMetricKit(input)
        let pending = try await client.reportSummaries()
        XCTAssertEqual(pending.count, 1); XCTAssertEqual(pending.first?.build, "3")
        XCTAssertEqual(pending.first?.kinds, ["crashDiagnostics"])
        XCTAssertEqual(pending.first?.deliveryFinished, false)
        await client.flush()
        let terminal = try await client.reportSummaries(); XCTAssertEqual(terminal.first?.deliveryFinished, true)
        let destination = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        addTeardownBlock { try? FileManager.default.removeItem(at: destination) }
        try await client.exportReports(to: destination)
        let files = try FileManager.default.contentsOfDirectory(at: destination, includingPropertiesForKeys: nil)
        XCTAssertFalse(try String(contentsOf: files[0], encoding: .utf8).contains("private-person"))
    }

    func testOriginalCaptureRequiresSeparateConsentAndNeverChangesRemoteBytes() async throws {
        let receiver = Receiver(); let client = try client(receiver); try await client.setConsent(true)
        try await client.ingestMetricKit(report)
        let folder = await client.originalReportsDirectory
        XCTAssertFalse(FileManager.default.fileExists(atPath: folder.path))
        try await client.setFullLocalCaptureConsent(true); try await client.ingestMetricKit(report)
        let originals = try FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)
        XCTAssertEqual(originals.count, 1); XCTAssertEqual(try Data(contentsOf: originals[0]), report)
        let destination = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        addTeardownBlock { try? FileManager.default.removeItem(at: destination) }
        try await client.exportOriginalReports(to: destination)
        XCTAssertEqual(try Data(contentsOf: destination.appendingPathComponent(originals[0].lastPathComponent)), report)
        await client.flush()
        let remote = await receiver.firstReport
        XCTAssertFalse(String(decoding: try XCTUnwrap(remote), as: UTF8.self).contains("remove@example.invalid"))
        try await client.setFullLocalCaptureConsent(false)
        XCTAssertFalse(FileManager.default.fileExists(atPath: folder.path))
        do { try await client.exportOriginalReports(to: destination); XCTFail() } catch DiagnosticsError.consentRequired { }
    }

}
