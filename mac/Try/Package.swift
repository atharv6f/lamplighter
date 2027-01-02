// swift-tools-version: 6.2
import PackageDescription

let package = Package(
    name: "Try", platforms: [.macOS("26.0")],
    dependencies: [.package(name: "Lamplighter", path: "..")],
    targets: [
        .executableTarget(
            name: "UpdateTry",
            dependencies: [
                .product(name: "AppUpdating", package: "Lamplighter"),
                .product(name: "Core", package: "Lamplighter"),
                .product(name: "MacAdapters", package: "Lamplighter"),
            ])
    ])
