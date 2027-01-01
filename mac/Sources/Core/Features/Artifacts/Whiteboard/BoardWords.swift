// The words of the tools on a whiteboard.

import Words

/// The words of the tools on a whiteboard.
public enum BoardWords {
    static let tools: AppWords = "Tools"
    static let select: AppWords = "Select (V)"
    static let note: AppWords = "Sticky note (N)"
    static let shape: AppWords = "Shape (S)"
    static let arrow: AppWords = "Arrow (L)"
    static let text: AppWords = "Text (T)"
    static let draw: AppWords = "Draw (P)"

    static let box: AppWords = "Box"
    static let oval: AppWords = "Oval"
    static let diamond: AppWords = "Diamond"

    static let lineUp: AppWords = "Line up"
    /// The button, and the name a new group has.
    static let group: AppWords = "Group"
    static let ungroup: AppWords = "Ungroup"
    static let duplicate: AppWords = "Duplicate"
    static let delete: AppWords = "Delete"

    /// The button that gives the board the whole window.
    public static let fullWindow: AppWords = "Full window"
    /// The one that brings the chat back.
    public static let showChat: AppWords = "Show the chat"

    static let tidyUp: AppWords = "Tidy up"
    static let undo: AppWords = "Undo"
    static let redo: AppWords = "Redo"
    static let zoomOut: AppWords = "Zoom out"
    static let zoomIn: AppWords = "Zoom in"
    /// The button that says how large the board is shown.
    static let showAll: AppWords = "Show everything"

    /// A board with nothing on it.
    static let empty: AppWords = "Double-click to add a box"
    /// What VoiceOver calls a line drawn with the pen, and a field for new words.
    static let drawing: AppWords = "Drawing"
    static let words: AppWords = "Words"

    static func color(_ color: Board.Color) -> AppWords {
        switch color {
        case .white: "White"
        case .blue: "Blue"
        case .sand: "Sand"
        case .green: "Green"
        case .rose: "Rose"
        }
    }
}
