// What a sentence made of the app's words and of records' text reads as.

@testable import Core

/// The sentence as one text. A character that would not be shown reads "?".
func readAloud(_ pieces: [MemoryPiece]) -> String {
    pieces.map { piece in
        switch piece {
        case .words(let words): words.text
        case .record(let text):
            text.drawnPieces.map { if case .shown(let shown) = $0 { shown } else { "?" } }.joined()
        case .chat: "a chat"
        }
    }.joined()
}
