// What the script that shows slides tells the app each time one is turned.

import Foundation
import Words

/// Which slide is shown.
public struct SlidesTurned: Equatable, Sendable {
    /// The slide, counted from 1.
    public let slide: Int
    /// How many there are.
    public let count: Int

    /// Reads the script's JSON. Nil for anything else: the page a script runs
    /// in is not the app's own.
    public init?(_ said: String) {
        guard let read = try? JSONDecoder().decode(Said.self, from: Data(said.utf8)),
            read.of > 0, (1...read.of).contains(read.slide)
        else { return nil }
        slide = read.slide
        count = read.of
    }

    private struct Said: Decodable {
        let slide: Int
        let of: Int
    }
}

/// The words round slides.
public enum SlidesWords {
    /// Shows the slides over the whole screen.
    public static let present: AppWords = "Present"

    /// Which slide is shown.
    public static func place(_ turned: SlidesTurned) -> AppWords {
        "Slide \(turned.slide) of \(turned.count)"
    }

    /// The buttons on the page, by the names its script has for them.
    static let onPage = [
        "type": "Text", "color": "Color", "forward": "Bring forward",
        "say": "Say what to change", "text": "Main", "quiet": "Quiet", "accent": "Accent",
        "page": "Background", "add": "Add a slide",
    ]
    /// The slide that the button adds, for you to type in.
    static let newSlide = """
        <section style="display:flex;flex-direction:column;gap:40px;padding:130px">\
        <h2 class="to-type">New slide</h2><p class="to-type">Type here</p></section>
        """

    /// Whether a box of the added slide still has the words it came with. A box
    /// keeps its class when you type in it, so the class alone doesn't say so,
    /// and the words alone may be your own.
    static func isUntouched(_ html: String) -> Bool {
        let hasMark = html.prefix { $0 != ">" }.contains("class=\"to-type\"")
        return hasMark
            && (html.hasSuffix(">New slide</h2>") || html.hasSuffix(">Type here</p>"))
    }
    /// Both you and somebody else gave a box other words.
    static let bothChanged: AppWords =
        "This changed while you were typing. What you typed is what stands here now."
    /// The box that was typed in was taken out meanwhile.
    static let gone: AppWords = "This was taken out while you were typing."
}
