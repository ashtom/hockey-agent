// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "BetaUpdates",
    platforms: [.iOS(.v15), .macOS(.v12)],
    products: [.library(name: "BetaUpdates", targets: ["BetaUpdates"])],
    targets: [
        .target(name: "BetaUpdates"),
        .testTarget(
            name: "BetaUpdatesTests",
            dependencies: ["BetaUpdates"]
        )
    ]
)
