import Foundation

@MainActor public final class BetaUpdatePresentationSession {
    public init() {}
    private var offeredBuilds: Set<String> = []
    private var presentationOwner: UUID?
    private var waiters: [(id: UUID, owner: UUID, continuation: CheckedContinuation<Bool, Never>)] = []

    /// Keep a distinct observed offer pending while another window or manual check owns the alert.
    public func acquireWhenAvailable(_ owner: UUID) async -> Bool {
        guard !Task.isCancelled else { return false }
        if acquire(owner) { return true }
        let waiter = UUID()
        return await withTaskCancellationHandler {
            await withCheckedContinuation { continuation in
                guard !Task.isCancelled else { continuation.resume(returning: false); return }
                waiters.append((waiter, owner, continuation))
            }
        } onCancel: {
            Task { @MainActor in self.cancelWaiter(waiter) }
        }
    }

    private func cancelWaiter(_ waiter: UUID) {
        guard let index = waiters.firstIndex(where: { $0.id == waiter }) else { return }
        waiters.remove(at: index).continuation.resume(returning: false)
    }
    public func acquire(_ owner: UUID) -> Bool {
        guard presentationOwner == nil else { return false }
        presentationOwner = owner
        return true
    }
    public func release(_ owner: UUID) {
        guard presentationOwner == owner else { return }
        presentationOwner = nil
        if !waiters.isEmpty {
            let waiter = waiters.removeFirst()
            presentationOwner = waiter.owner
            waiter.continuation.resume(returning: true)
        }
    }

    /// Claim before presenting so dismissal, installer return and another window cannot
    /// offer the same build again while this app is running.
    public func claim(build: String) -> Bool { offeredBuilds.insert(build).inserted }
}
