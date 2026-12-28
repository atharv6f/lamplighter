// The script that gives an open page another look, so that it stays where it
// was scrolled to and keeps what is being typed.

/// The script that gives an open page another look.
public enum LookScript {
    /// Its name, which its function is called by.
    public static let name = "look"

    /// A page's style, where the script finds it.
    static func element(_ style: String) -> String { "<style data-look>\(style)</style>" }

    /// The script. `wear` puts a style in place of the page's.
    public static let source = """
        return {
            wear: style => { document.querySelector('style[data-look]').textContent = style },
        }
        """
}
