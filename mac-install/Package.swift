// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "BetaMacInstall",
    platforms: [.macOS(.v13)],
    products: [.library(name: "BetaMacInstall", targets: ["BetaMacInstall"])],
    dependencies: [
        .package(url: "https://github.com/pointum/LetsMove.git", from: "2.2.0")
    ],
    targets: [
        .target(
            name: "BetaMacInstall",
            dependencies: [.product(name: "LetsMove", package: "LetsMove")]
        ),
        .testTarget(name: "BetaMacInstallTests", dependencies: ["BetaMacInstall"])
    ]
)
