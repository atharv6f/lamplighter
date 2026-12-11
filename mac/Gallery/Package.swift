// swift-tools-version: 6.3

// The gallery: a picture of each of the app's parts, drawn on a Mac and
// compared with the picture saved beside this file. It is a package of its
// own so that its one dependency, the picture library, never reaches the
// app's package. `Package.resolved` pins that library's exact version, and the
// job builds with `--only-use-versions-from-resolved-file`.

import PackageDescription

let package = Package(
    name: "Gallery",
    platforms: [.macOS(.v26)],
    dependencies: [
        .package(path: ".."),
        .package(url: "https://github.com/pointfreeco/swift-snapshot-testing", exact: "1.19.7"),
    ],
    targets: [
        .testTarget(
            name: "GalleryTests",
            dependencies: [
                .product(name: "Design", package: "mac"),
                .product(name: "Core", package: "mac"),
                .product(name: "Screens", package: "mac"),
                .product(name: "TestKit", package: "mac"),
                .product(name: "SnapshotTesting", package: "swift-snapshot-testing"),
            ],
            swiftSettings: [.treatAllWarnings(as: .error)]
        )
    ]
)
