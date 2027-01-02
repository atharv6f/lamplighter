// swift-tools-version: 6.3

// The Mac app's code, apart from the two apps themselves, which `project.yml`
// describes. Each target names every target it imports, and the build refuses
// an import it did not name (`--explicit-target-dependency-import-check
// error`), so this file is the import rule. `Tests/CoreTests/ImportRules.swift`
// is the second guard: it also checks the Apple frameworks each target may use.

import PackageDescription

// Every target is built in Swift 6 language mode, where a data race does not
// compile, and a warning fails the build.
let strict: [SwiftSetting] = [.treatAllWarnings(as: .error)]

// The one package of somebody else's that is linked in, at one version.
var packages: [Package.Dependency] = []

// The portable targets use Foundation, Observation and the standard library
// only, so they build and run their tests on Linux as well as on a Mac.
var products: [Product] = []

var targets: [Target] = [
    .target(name: "LinkRecords", swiftSettings: strict),
    .target(name: "Ports", swiftSettings: strict),
    .target(name: "Words", swiftSettings: strict),
    .target(
        name: "Core",
        dependencies: ["LinkRecords", "Ports", "Words"],
        swiftSettings: strict
    ),
    .target(name: "ReminderDesk", swiftSettings: strict),
    .target(
        name: "TestKit",
        dependencies: ["Core", "Ports", "LinkRecords", "Words"],
        swiftSettings: strict
    ),
    .target(name: "PortChecks", dependencies: ["Ports"], swiftSettings: strict),
    .testTarget(
        name: "LinkRecordsTests",
        dependencies: ["LinkRecords"],
        exclude: ["samples.json"],
        swiftSettings: strict
    ),
    .testTarget(
        name: "FixtureTests",
        dependencies: ["Core", "TestKit"],
        swiftSettings: strict
    ),
    .testTarget(
        name: "ReminderDeskTests", dependencies: ["ReminderDesk"], swiftSettings: strict),
    .testTarget(
        name: "CoreTests",
        dependencies: ["Core", "TestKit", "Words", "PortChecks", "Ports"],
        swiftSettings: strict
    ),
]

// The targets that touch macOS or draw are listed only when the manifest is
// read on a Mac, so Linux never tries to build them.
#if os(macOS)
    packages += [
        .package(url: "https://github.com/sparkle-project/Sparkle", exact: "2.11.2")
    ]
    targets += [
        .target(name: "MacAdapters", dependencies: ["Ports"], swiftSettings: strict),
        // Apart from the other adapters, so only the owner's app holds Sparkle.
        .target(
            name: "AppUpdating",
            dependencies: ["Ports", .product(name: "Sparkle", package: "Sparkle")],
            swiftSettings: strict
        ),
        // The typeface files and their licences are copied as one folder,
        // so each licence stays beside its typeface. GitHub's mark lies in a
        // folder with its licence the same way. The icons are the app's own.
        .target(
            name: "Design",
            dependencies: ["Words"],
            resources: [
                .copy("Resources/Fonts"), .copy("Resources/Icons"), .copy("Resources/Logos"),
            ],
            swiftSettings: strict
        ),
        // highlight.js 11.11.1, its common languages, from its own release
        // (`@highlightjs/cdn-assets`), with its licence beside it. It colours
        // a reply's code in the Mac's own JavaScript engine, offline. Mermaid
        // 12.4.1 (`mermaid` on npm, `dist/mermaid.min.js`), with its licence
        // beside it, draws a reply's diagrams in a hidden page, offline. The
        // scripts for slides are the app's own.
        .target(
            name: "Screens",
            dependencies: ["Core", "Design", "LinkRecords", "Words"],
            resources: [
                .copy("Resources/Highlight"), .copy("Resources/Mermaid"),
                .copy("Resources/Slides"), .copy("Resources/Tour"),
            ],
            swiftSettings: strict
        ),
        .testTarget(name: "DesignTests", dependencies: ["Design"], swiftSettings: strict),
        .testTarget(
            name: "ScreensTests",
            dependencies: ["Core", "Design", "LinkRecords", "Screens", "TestKit"],
            swiftSettings: strict
        ),
        .testTarget(
            name: "MacAdaptersTests",
            dependencies: ["MacAdapters", "PortChecks", "Ports"],
            swiftSettings: strict
        ),
        // The app's link against the service's Python fake, and the whole
        // service, on a real socket. It needs the Python project set up, so
        // `make mac-check` leaves it out and the `mac-link` job runs it alone.
        .testTarget(
            name: "TwoSidedTests",
            dependencies: ["Core", "LinkRecords", "MacAdapters", "Ports", "TestKit"],
            swiftSettings: strict
        ),
    ]
    // The gallery's package, in `Gallery/`, draws the design's parts. The
    // two apps in `project.yml` link the core, the screens and the adapters,
    // and only the trial app links the test kit.
    // The small app for Reminders links the desk alone.
    products += [
        .library(name: "Design", targets: ["Design"]),
        .library(name: "Core", targets: ["Core"]),
        .library(name: "Screens", targets: ["Screens"]),
        .library(name: "MacAdapters", targets: ["MacAdapters"]),
        .library(name: "AppUpdating", targets: ["AppUpdating"]),
        .library(name: "TestKit", targets: ["TestKit"]),
        .library(name: "ReminderDesk", targets: ["ReminderDesk"]),
    ]
#endif

let package = Package(
    name: "Lamplighter",
    platforms: [.macOS(.v26)],
    products: products,
    dependencies: packages,
    targets: targets
)
