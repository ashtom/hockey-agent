// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "BetaDiagnostics",
    platforms: [.iOS(.v15), .macOS(.v12), .macCatalyst(.v15)],
    products: [.library(name: "BetaDiagnostics", targets: ["BetaDiagnostics"])],
    targets: [
        .target(name: "BetaDiagnostics"),
        .testTarget(
            name: "BetaDiagnosticsTests",
            dependencies: ["BetaDiagnostics"],
            resources: [.copy("Fixtures")]
        )
    ]
)
