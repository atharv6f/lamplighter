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

    /// The text of the page a still picture of the artifact is taken of, or nil
    /// when it should have none. A page that keeps its rows in a sheet has
    /// none: its numbers come from its code, which doesn't run for a picture,
    /// so it would show the ones the page was written with.
    public static func pictured(_ shown: ShownArtifact) -> String? {
        shown.rowsSheet == nil ? text(of: shown) : nil
    }

    /// A page is one part, whose body holds the text as it was written.
    private static func page(_ parts: [ArtifactPart]) -> String? {
        guard parts.count == 1, parts[0].kind == "page",
            case .string(let html) = parts[0].body["html"]
        else { return nil }
        return html
    }
}
