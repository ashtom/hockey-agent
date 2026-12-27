import Foundation
import Security

public enum InstallationError: LocalizedError {
    case invalidBundle, unsigned, differentApplication, destinationExists, sandboxed, unwritable
    public var errorDescription: String? {
        switch self {
        case .invalidBundle: "The application bundle could not be identified."
        case .unsigned: "The application signature could not be verified."
        case .differentApplication: "A different application already uses this destination name."
        case .destinationExists: "The destination already exists."
        case .sandboxed: "This sandboxed application requires a user-driven Finder installation."
        case .unwritable: "No writable Applications folder is available for this installation."
        }
    }
}

/// Signature and existing-destination preflight for the pinned upstream installer.
public struct ApplicationInstaller {
    public struct Identity: Equatable, Sendable {
        public let identifier: String
        public let team: String
        public let codeHash: Data
        public init(identifier: String, team: String, codeHash: Data) {
            self.identifier = identifier; self.team = team; self.codeHash = codeHash
        }
    }
    private let verify: (URL) throws -> Identity
    public init() { verify = Self.signedIdentity }
    // Test seam is internal so production callers cannot accidentally skip signature verification.
    init(verify: @escaping (URL) throws -> Identity) { self.verify = verify }

    /// Refuse replacing an unrelated app before LetsMove can trash or activate an existing copy.
    public func validate(source: URL, applications: [URL]) throws {
        guard source.pathExtension == "app", let identifier = Bundle(url: source)?.bundleIdentifier else { throw InstallationError.invalidBundle }
        let identity = try verify(source)
        guard identity.identifier == identifier, !identity.team.isEmpty, !identity.codeHash.isEmpty else { throw InstallationError.unsigned }
        for directory in applications {
            let destination = directory.appendingPathComponent(source.lastPathComponent)
            if FileManager.default.fileExists(atPath: destination.path) {
                let other = try verify(destination)
                guard other.identifier == identity.identifier, other.team == identity.team else { throw InstallationError.differentApplication }
            }
        }
    }
    /// Validates all nested signed code and resources, including every architecture.
    public static func signedIdentity(_ application: URL) throws -> Identity {
        var code: SecStaticCode?
        guard SecStaticCodeCreateWithPath(application as CFURL, [], &code) == errSecSuccess, let code,
              SecStaticCodeCheckValidity(code, SecCSFlags(rawValue: kSecCSCheckAllArchitectures | kSecCSCheckNestedCode | kSecCSStrictValidate), nil) == errSecSuccess else { throw InstallationError.unsigned }
        var information: CFDictionary?
        guard SecCodeCopySigningInformation(code, SecCSFlags(rawValue: kSecCSSigningInformation), &information) == errSecSuccess,
              let dictionary = information as? [String: Any],
              let identifier = dictionary[kSecCodeInfoIdentifier as String] as? String,
              let team = dictionary[kSecCodeInfoTeamIdentifier as String] as? String,
              let hash = dictionary[kSecCodeInfoUnique as String] as? Data else { throw InstallationError.unsigned }
        return Identity(identifier: identifier, team: team, codeHash: hash)
    }
}
