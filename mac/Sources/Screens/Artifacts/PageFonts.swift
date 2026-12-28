// The app's own font in an artifact's page. A page is drawn by a process of
// WebKit's, which doesn't have the fonts the app registers for itself, and the
// walls let it fetch none. So the font goes into the page.

import Core
import Design
import Foundation
import LinkRecords

/// The app's own font, for the pages whose look asks for it.
enum PageFonts {
    /// The page, with the font in it when its look uses it.
    static func added(to html: String, look: ArtifactLook) -> String {
        guard [look.headingFont, look.textFont].contains(Typefaces.titlesFamily) else {
            return html
        }
        return added(to: html)
    }

    /// The page, with the font in it.
    static func added(to html: String) -> String { style + html }

    private static let style: String = {
        guard let font = Typefaces.titlesFile() else { return "" }
        return "<style>@font-face{font-family:\"\(Typefaces.titlesFamily)\";"
            + "font-weight:200 800;src:url(data:font/ttf;base64,\(font.base64EncodedString()))}"
            + "</style>"
    }()
}
