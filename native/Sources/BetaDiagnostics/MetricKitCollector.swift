import Foundation
#if canImport(MetricKit)
import MetricKit

/// Retain this subscriber for the application lifetime. No signal handlers or exception hooks.
public final class MetricKitCollector: NSObject, MXMetricManagerSubscriber, @unchecked Sendable {
    private let client: DiagnosticsClient
    private let lock = NSLock()
    private var subscribed = false
    public init(client: DiagnosticsClient) { self.client = client; super.init() }
    public func start() async {
        guard await client.isEnabled else { return }
        let first = lock.withLock { if subscribed { return false }; subscribed = true; return true }
        guard first else { return }
        MXMetricManager.shared.add(self)
        receive(MXMetricManager.shared.pastDiagnosticPayloads)
    }
    public func stop() {
        let active = lock.withLock { let value = subscribed; subscribed = false; return value }
        if active { MXMetricManager.shared.remove(self) }
    }
    public func didReceive(_ payloads: [MXDiagnosticPayload]) { receive(payloads) }
    private func receive(_ payloads: [MXDiagnosticPayload]) {
        let reports = payloads.map { $0.jsonRepresentation() }
        Task {
            for report in reports { try? await client.ingestMetricKit(report) }
            await client.flush()
        }
    }
    deinit { if subscribed { MXMetricManager.shared.remove(self) } }
}
#endif
