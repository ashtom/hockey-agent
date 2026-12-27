#if os(iOS) && !targetEnvironment(macCatalyst)
import SwiftUI

/// Create one controller per window. Share its repository and presentation session across windows.
@MainActor public final class BetaUpdateController: ObservableObject {
    @Published public private(set) var offer: BetaUpdate?
    @Published public private(set) var feedback: String?
    private let repository: BetaUpdateRepository
    private let session: BetaUpdatePresentationSession
    private let installedBuild: String
    private var owner: UUID?
    private var checking = false
    public init(repository: BetaUpdateRepository, session: BetaUpdatePresentationSession, installedBuild: String) {
        self.repository = repository
        self.session = session
        self.installedBuild = installedBuild
    }
    public var isPresented: Bool { offer != nil || feedback != nil }
    public func dismiss() {
        offer = nil
        feedback = nil
        if let owner { session.release(owner) }
        owner = nil
    }
    public func checkManually() async {
        guard !checking else { return }
        checking = true
        defer { checking = false }
        let id = UUID()
        guard await session.acquireWhenAvailable(id) else { return }
        owner = id
        do {
            let update = try await repository.check(installedBuild: installedBuild, fresh: true)
            guard !Task.isCancelled else { dismiss(); return }
            if let update { _ = session.claim(build: update.build); offer = update }
            else { feedback = "You have the latest version available for this device." }
        } catch {
            guard !Task.isCancelled else { dismiss(); return }
            feedback = "Couldn’t check for updates. Try again later."
        }
    }
    public func observeWhileActive() async {
        let stream = await repository.updates(installedBuild: installedBuild)
        let refresh = Task {
            while !Task.isCancelled {
                _ = try? await repository.check(installedBuild: installedBuild)
                do { try await Task.sleep(nanoseconds: 3_600_000_000_000) } catch { return }
            }
        }
        defer { refresh.cancel(); dismiss() }
        for await update in stream {
            guard !Task.isCancelled else { return }
            guard update != nil else { continue }
            let id = UUID()
            guard await session.acquireWhenAvailable(id) else { return }
            guard !Task.isCancelled else { session.release(id); return }
            // Re-read after waiting. Another check may have advanced the release.
            let latest = await repository.current(installedBuild: installedBuild)
            guard !Task.isCancelled else { session.release(id); return }
            guard let latest, session.claim(build: latest.build) else { session.release(id); continue }
            owner = id
            offer = latest
        }
    }
}

public struct BetaUpdatePrompt: ViewModifier {
    @ObservedObject private var controller: BetaUpdateController
    @Environment(\.scenePhase) private var phase
    @Environment(\.openURL) private var openURL
    private let appName: String
    public init(controller: BetaUpdateController, appName: String) {
        self.controller = controller
        self.appName = appName
    }
    public func body(content: Content) -> some View {
        content.task(id: phase) {
            guard phase == .active else { return }
            await controller.observeWhileActive()
        }
        .alert(controller.offer == nil ? "Check for Updates" : "Update available", isPresented: Binding(
            get: { controller.isPresented }, set: { if !$0 { controller.dismiss() } }
        )) {
            if let update = controller.offer {
                Button("Cancel", role: .cancel) { controller.dismiss() }
                Button("Update") {
                    openURL(update.installURL) { accepted in
                        if !accepted { openURL(update.downloadPage) }
                    }
                    controller.dismiss()
                }
            } else { Button("OK", role: .cancel) { controller.dismiss() } }
        } message: {
            if let update = controller.offer {
                Text("\(appName) \(update.version.map { $0 + " " } ?? "")(build \(update.build)) is available. Would you like to install it?")
            } else { Text(controller.feedback ?? "") }
        }
    }
}
#endif
