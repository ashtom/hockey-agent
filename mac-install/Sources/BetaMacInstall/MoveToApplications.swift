import AppKit
import Security
import Darwin
import LetsMove

/// Call once after the first real window becomes active, outside SwiftUI's update transaction.
@MainActor public final class MoveToApplications {
    private var checked = false
    private let defaults = UserDefaults.standard
    public init() {}

    public func checkOnce(developerEnabled: Bool, harnessPrefixes: [String] = ["--uitesting", "--demo", "--test"], beginRelocation: @escaping () -> Bool, endRelocation: @escaping () -> Void) {
        guard !checked else { return }; checked = true
        guard developerEnabled, Self.productionLaunchAllowed,
              !ProcessInfo.processInfo.arguments.dropFirst().contains(where: { argument in harnessPrefixes.contains(where: { argument.hasPrefix($0) }) }),
              let _ = Bundle.main.bundleIdentifier else { return }
        let suppressionKey = "moveToApplicationsFolderAlertSuppress"
        let source = Bundle.main.bundleURL.standardizedFileURL
        let installedRoots = [URL(fileURLWithPath: "/Applications"), FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Applications")]
        guard !installedRoots.contains(where: { source.path == $0.path || source.path.hasPrefix($0.path + "/") }),
              !defaults.bool(forKey: suppressionKey) else { return }
        DispatchQueue.main.async { [weak self] in
            guard let self, beginRelocation() else { return }
            defer { endRelocation() }
            do {
                if let task = SecTaskCreateFromSelf(nil),
                   SecTaskCopyValueForEntitlement(task, "com.apple.security.app-sandbox" as CFString, nil) as? Bool == true {
                    throw InstallationError.sandboxed
                }
                guard let preferred = Self.preferredApplicationsDirectory() else { throw InstallationError.unwritable }
                try ApplicationInstaller().validate(source: source, applications: [preferred])
                LetsMove.moveToApplicationsFolderIfNecessary()
            } catch { self.showFailure(error.localizedDescription) }
        }
    }
    private func showFailure(_ details: String) {
        let alert = NSAlert(); alert.messageText = "Couldn’t install the app in Applications"
        alert.informativeText = "Quit the app and use Finder to copy it to Applications. If a copy already exists, review it before replacing it.\n\n" + details
        alert.addButton(withTitle: "OK"); alert.runModal()
    }
    /// Mirrors the pinned upstream folder selection so preflight checks only its actual destination.
    public static func preferredApplicationsDirectory() -> URL? {
        let manager = FileManager.default
        if let user = manager.urls(for: .applicationDirectory, in: .userDomainMask).first,
           let contents = try? manager.contentsOfDirectory(at: user, includingPropertiesForKeys: nil, options: [.skipsHiddenFiles]),
           contents.contains(where: { $0.pathExtension == "app" }), manager.isWritableFile(atPath: user.path) { return user }
        guard let local = manager.urls(for: .applicationDirectory, in: .localDomainMask).last,
              manager.isWritableFile(atPath: local.path) else { return nil }
        return local
    }
    public static var productionLaunchAllowed: Bool {
        #if DEBUG
        return false
        #else
        let process = ProcessInfo.processInfo
        guard !process.environment.keys.contains(where: { $0.hasPrefix("XCTest") || $0.hasPrefix("TEST_RUNNER_") || $0.hasPrefix("__XCODE_") }),
              process.environment["XCODE_RUNNING_FOR_PREVIEWS"] != "1" else { return false }
        var info = kinfo_proc(); var count = MemoryLayout<kinfo_proc>.stride
        var name: [Int32] = [CTL_KERN, KERN_PROC, KERN_PROC_PID, getpid()]
        let status = name.withUnsafeMutableBufferPointer { sysctl($0.baseAddress, UInt32($0.count), &info, &count, nil, 0) }
        return status == 0 && (info.kp_proc.p_flag & P_TRACED) == 0
        #endif
    }
}
