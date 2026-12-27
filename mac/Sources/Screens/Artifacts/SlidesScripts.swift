// The app's own scripts for slides, which lie in the app as files.

import Foundation

/// The app's own scripts for slides.
enum SlidesScripts {
    /// Draws the charts. The other two count on it.
    static let charts = PageScript(name: "charts", source: source("charts"))
    /// Says where everything on each slide is.
    static let measure = PageScript(name: "measure", source: source("measure"))
    private static let stageSource = source("stage")

    /// Shows one slide large and the others small, and says which is shown.
    @MainActor static func stage(heard: @escaping @MainActor (String) -> Void) -> PageScript {
        PageScript(name: "stage", source: stageSource, heard: heard)
    }

    /// The text of a script the app carries, read by its path in the app,
    /// never by an address, which could reach the network. The app is built
    /// with all three, and a test looks for them.
    private static func source(_ name: String) -> String {
        let path = Bundle.module.path(forResource: name, ofType: "js", inDirectory: "Slides")
        let bytes = path.flatMap { FileManager.default.contents(atPath: $0) } ?? Data()
        return String(decoding: bytes, as: UTF8.self)
    }
}
