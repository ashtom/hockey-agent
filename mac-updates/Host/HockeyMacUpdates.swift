#if os(macOS) || targetEnvironment(macCatalyst)
import Foundation
import Darwin

/// Retain one instance for the app. Lifecycle callbacks run on the main actor.
@MainActor final class HockeyMacUpdates: NSObject {
    private let prepare: @MainActor () async -> String?
    private let initialBlocker: @MainActor () -> String?
    private let blocker: @MainActor () -> String?
    private let isBetaSession: @MainActor () -> Bool
    private var host: NSObject?

    /// isBetaSession must exclude the app's own demo, harness, and store-distribution modes.
    init(isBetaSession: @escaping @MainActor () -> Bool,
         prepare: @escaping @MainActor () async -> String?,
         initialBlocker: (@MainActor () -> String?)? = nil,
         blocker: @escaping @MainActor () -> String?) {
        self.isBetaSession = isBetaSession
        self.prepare = prepare
        self.initialBlocker = initialBlocker ?? blocker
        self.blocker = blocker
    }

    private var canStart: Bool {
        #if DEBUG
        return false
        #else
        let process = ProcessInfo.processInfo
        guard isBetaSession(), process.environment["XCODE_RUNNING_FOR_PREVIEWS"] != "1",
              !process.environment.keys.contains(where: {
                  $0.hasPrefix("XCTest") || $0.hasPrefix("TEST_RUNNER_") || $0.hasPrefix("__XCODE_")
              }) else { return false }
        var info = kinfo_proc()
        var size = MemoryLayout<kinfo_proc>.stride
        var name: [Int32] = [CTL_KERN, KERN_PROC, KERN_PROC_PID, getpid()]
        return sysctl(&name, 4, &info, &size, nil, 0) == 0 && (info.kp_proc.p_flag & P_TRACED) == 0
        #endif
    }

    /// Call on first active scene, after checking application installation.
    @discardableResult func start() -> Bool {
        guard canStart else { return false }
        if host != nil { return true }
        guard let value = Bundle.main.object(forInfoDictionaryKey: "SUFeedURL") as? String,
              let feed = URLComponents(string: value), feed.scheme == "https",
              feed.host?.isEmpty == false, feed.user == nil, feed.password == nil,
              feed.path == "/appcast.xml", feed.fragment == nil, feed.query == nil,
              let url = feed.url,
              let directory = Bundle.main.builtInPlugInsURL,
              let bundle = Bundle(url: directory.appendingPathComponent("HockeyUpdater.bundle")),
              bundle.load(), let principal = bundle.principalClass as? NSObject.Type else { return false }

        let updater = principal.init()
        let register = NSSelectorFromString("setRestartCoordinator:")
        let start = NSSelectorFromString("startWithFeedURL:")
        guard updater.responds(to: register), updater.responds(to: start),
              updater.responds(to: NSSelectorFromString("checkForUpdates")) else { return false }
        _ = updater.perform(register, with: self)
        guard let result = updater.perform(start, with: url as NSURL)?.takeUnretainedValue() as? NSNumber,
              result.boolValue else { return false }
        host = updater
        return true
    }

    @discardableResult func checkForUpdates() -> Bool {
        guard start(), let host else { return false }
        _ = host.perform(NSSelectorFromString("checkForUpdates"))
        return true
    }

    @objc(prepareForUpdateRestart:)
    func prepareForUpdateRestart(_ completion: @escaping @convention(block) (NSString?) -> Void) {
        Task { @MainActor in
            let reason = await prepare()
            completion(reason as NSString?)
        }
    }

    @objc(updateRestartInitialBlocker)
    func updateRestartInitialBlocker() -> NSString? { initialBlocker() as NSString? }

    @objc(updateRestartBlocker)
    func updateRestartBlocker() -> NSString? { blocker() as NSString? }
}
#endif
