// swift-tools-version: 6.0
import PackageDescription
let package = Package(name: "BetaMacInstall", platforms: [.macOS(.v13)], products: [.library(name: "BetaMacInstall", targets: ["BetaMacInstall"])], dependencies: [.package(url: "https://github.com/pointum/LetsMove.git", revision: "e00866b823fe503124d306332a2df8dcb3403ed6")], targets: [.target(name: "BetaMacInstall", dependencies: [.product(name: "LetsMove", package: "LetsMove")]), .testTarget(name: "BetaMacInstallTests", dependencies: ["BetaMacInstall"])])
