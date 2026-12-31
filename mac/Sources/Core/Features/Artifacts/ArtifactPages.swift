// From an artifact to the text of the page that shows it: one function for
// each type.

import LinkRecords

/// The text of the page that shows an artifact.
public enum ArtifactPages {
    /// The page's text, or nil when this version of the app can't show the
    /// artifact. The text goes behind the walls round every page.
    public static func text(of shown: ShownArtifact) -> String? {
        switch shown.artifact.type {
        case .document: DocumentPage.text(of: shown.parts, look: shown.look, version: shown.version)
        case .page: page(shown.parts)
        case .slides: SlidesPage.text(shown.parts, look: shown.look)
        default: nil
        }
    }

    /// The text of a still picture of an artifact, for its card: nothing in
    /// it can be typed in or dragged. Nil as `text(of:)` gives it.
    @concurrent public static func still(of shown: ShownArtifact) async -> String? {
        switch shown.artifact.type {
        case .sheet: SheetPage.text(of: shown.tables, look: shown.look, canWrite: false)
        case .whiteboard: await BoardDrawing.drawn(shown).page
        default: text(of: shown)
        }
    }

    /// Whether a still picture shows the artifact as it is. A page that keeps
    /// its rows in a sheet gets its numbers from its code, which doesn't run
    /// for one, so it would show the ones the page was written with.
    public static func looksRightStill(_ shown: ShownArtifact) -> Bool {
        shown.rowsSheet == nil && ArtifactWords.type(shown.artifact.type) != nil
    }

    /// A page is one part, whose body holds the text as it was written.
    private static func page(_ parts: [ArtifactPart]) -> String? {
        guard parts.count == 1, parts[0].kind == "page",
            case .string(let html) = parts[0].body["html"]
        else { return nil }
        return html
    }
}
