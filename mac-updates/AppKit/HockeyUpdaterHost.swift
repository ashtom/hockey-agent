import AppKit
import Foundation
import Sparkle

/// Sparkle runs in a native macOS bundle because its update windows use AppKit.
@MainActor
@objc(HockeyUpdaterHost)
final class HockeyUpdaterHost: NSObject, SPUUpdaterDelegate {
    private var updater: SPUUpdater?
    private var restartCoordinator: NSObject?
    private var preparationStarted = false
    private var restartApproved = false
    private var refusal: String?
    private var preparationGeneration = UUID()

    @objc(setRestartCoordinator:)
    func setRestartCoordinator(_ coordinator: NSObject) {
        restartCoordinator = coordinator
    }

    @objc(startWithFeedURL:)
    func start(with feedURL: URL) -> NSNumber {
        if updater != nil { return true }
        let host = Bundle.main
        guard let configuredFeed = host.object(forInfoDictionaryKey: "SUFeedURL") as? String,
              URL(string: configuredFeed) == feedURL,
              let publicKey = host.object(forInfoDictionaryKey: "SUPublicEDKey") as? String,
              Data(base64Encoded: publicKey)?.count == 32 else { return false }
        let driver = SPUStandardUserDriver(hostBundle: host, delegate: nil)
        let updater = SPUUpdater(hostBundle: host, applicationBundle: host, userDriver: driver, delegate: self)
        do {
            try updater.start()
            _ = updater.clearFeedURLFromUserDefaults()
            self.updater = updater
            return true
        } catch { return false }
    }

    @objc func checkForUpdates() { updater?.checkForUpdates() }

    func updater(_ updater: SPUUpdater, shouldPostponeRelaunchForUpdate item: SUAppcastItem,
                 untilInvokingBlock installHandler: @escaping () -> Void) -> Bool {
        preparationStarted = true
        restartApproved = false
        let generation = UUID()
        preparationGeneration = generation
        let selector = NSSelectorFromString("prepareForUpdateRestart:")
        guard let coordinator = restartCoordinator, coordinator.responds(to: selector) else {
            refusal = "Close any open editors and check for updates again."
            DispatchQueue.main.async { installHandler() }
            return true
        }
        let completion: @convention(block) (NSString?) -> Void = { [weak self] message in
            Task { @MainActor in
                guard let self, self.preparationGeneration == generation else { return }
                if let message {
                    self.refusal = message as String
                    installHandler()
                    return
                }
                // UIKit dismissal and its AppKit sheet teardown finish on later run-loop turns.
                let deadline = Date().addingTimeInterval(5)
                while self.hasNativePresentation && Date() < deadline {
                    try? await Task.sleep(for: .milliseconds(50))
                    guard self.preparationGeneration == generation else { return }
                }
                self.refusal = self.blocker ?? (self.hasNativePresentation ? "Close the open dialog, then check for updates again." : nil)
                self.restartApproved = self.refusal == nil
                installHandler()
            }
        }
        _ = coordinator.perform(selector, with: completion as AnyObject)
        return true
    }

    func updaterShouldRelaunchApplication(_ updater: SPUUpdater) -> Bool {
        // Sparkle asks this before the postponement hook, and again for every retry.
        guard preparationStarted else {
            if let reason = blocker(using: "updateRestartInitialBlocker") {
                DispatchQueue.main.async { [weak self] in self?.showRefusal(reason) }
                return false
            }
            return true
        }
        let message = refusal ?? blocker ?? (hasNativePresentation ? "Close the open dialog, then check for updates again." : nil)
        guard restartApproved, message == nil else {
            restartApproved = false
            let explanation = message ?? "Finish saving your changes, then check for updates again."
            DispatchQueue.main.async { [weak self] in self?.showRefusal(explanation) }
            return false
        }
        return true
    }

    private var hasNativePresentation: Bool {
        NSApp.modalWindow != nil || NSApp.windows.contains { $0.attachedSheet != nil }
    }

    private var blocker: String? { blocker(using: "updateRestartBlocker") }

    private func blocker(using name: String) -> String? {
        let selector = NSSelectorFromString(name)
        guard let coordinator = restartCoordinator, coordinator.responds(to: selector) else {
            return "Close any open editors and check for updates again."
        }
        return coordinator.perform(selector)?.takeUnretainedValue() as? String
    }

    private func showRefusal(_ message: String) {
        let alert = NSAlert()
        alert.messageText = "Finish your work before updating"
        alert.informativeText = message
        alert.addButton(withTitle: "OK")
        if let window = NSApp.keyWindow, window.attachedSheet == nil, NSApp.modalWindow == nil {
            alert.beginSheetModal(for: window)
        } else { alert.runModal() }
    }

    func updater(_ updater: SPUUpdater, didFinishUpdateCycleFor updateCheck: SPUUpdateCheck, error: Error?) {
        preparationGeneration = UUID()
        preparationStarted = false
        restartApproved = false
        refusal = nil
    }
}
