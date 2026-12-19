// The words the views of text write themselves.

import Words

/// The words of the views of text.
enum TextWords {
    /// The one entry of a selected text's menu, and a control that copies.
    static let copy: AppWords = "Copy"
    /// A control that copies, for a moment once the clipboard took the text,
    /// so a press is seen to have done something. VoiceOver says it too.
    static let copied: AppWords = "Copied"
    /// The entry of the menu of a reply's "Copy" that copies the reply as
    /// the model wrote it, its marks for headings, lists and code kept.
    static let copyAsMarkdown: AppWords = "Copy as Markdown"
    /// The control of a code block that wraps its long lines.
    static let wrap: AppWords = "Wrap"
    /// The same control once the lines wrap, which sets them back on one
    /// line each.
    static let unwrap: AppWords = "Unwrap"
    /// A link card's control that copies the link's address.
    static let copyAddress: AppWords = "Copy address"
    /// A link card's control that opens the address in the owner's browser.
    static let openInBrowser: AppWords = "Open in browser"
    /// A link card's line in a private chat, in place of opening.
    static let privateOpensNothing: AppWords =
        "A private chat opens nothing outside this Mac. Copy the address to open it yourself."

    /// A link card's line when the Mac did not open the address.
    static let notOpened: AppWords =
        "macOS could not open it. Copy the address to open it yourself."

    /// The control under a table that copies it as tab-separated text.
    static let copyTable: AppWords = "Copy table"
    /// What a table's Copy copies, for VoiceOver.
    static let copyTheTable: AppWords = "Copy the table"
    /// What a code block's Copy copies, for VoiceOver.
    static let copyTheCode: AppWords = "Copy the code"

    /// The control under a folded code block that shows all its lines.
    static func showAllLines(_ count: Int) -> AppWords {
        "Show all \(count) lines"
    }
}
