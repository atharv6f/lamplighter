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
}
