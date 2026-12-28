// What the page of slides says when you change something on it, and what it
// is told back.

import Foundation
import LinkRecords
import Words

/// A change made by hand on the page of slides.
struct SlidesSaid: Decodable, Equatable {
    enum Change: String, Decodable {
        /// A thing got another place, size, color or level.
        case arrange
        /// The words of a box were typed anew.
        case write
        /// All the words of a box were taken out.
        case remove
        /// Another slide is wanted.
        case add
        /// The words of a box as they are while they are typed. Without any,
        /// nothing is typed any more.
        case draft
    }

    let change: Change
    /// What the page calls it, for the answer. A draft gets none.
    let id: String?
    /// The version it was made on.
    let version: Int
    /// The box, or a box in the card that was changed.
    let part: String?
    /// How far up from the box the card is. 0 for the box itself.
    let up: Int?
    /// All the boxes in the card.
    let holds: [String]?
    /// The styles to give the thing.
    let style: [String: String]?
    /// The box as it was typed.
    let html: String?
    /// The slide that the new one follows.
    let after: String?

    init?(_ text: String) {
        guard let said = try? JSONDecoder().decode(Self.self, from: Data(text.utf8)) else {
            return nil
        }
        self = said
    }

    /// The change as the service takes it. Nil when something in it is
    /// missing.
    var asked: ArtifactChangeAsked? {
        switch change {
        case .arrange:
            guard let part, let style else { return nil }
            let settings = Settings(style: style, up: up ?? 0, holds: holds ?? [])
            guard let data = try? JSONEncoder().encode(settings) else { return nil }
            return ArtifactChangeAsked(
                kind: .arrange, part: part, settings: String(decoding: data, as: UTF8.self))
        case .write, .draft:
            guard let part, let html else { return nil }
            return ArtifactChangeAsked(kind: .write, part: part, text: html)
        case .remove:
            guard let part else { return nil }
            return ArtifactChangeAsked(kind: .remove, part: part)
        case .add:
            guard let after else { return nil }
            return ArtifactChangeAsked(kind: .add, text: SlidesWords.newSlide, after: after)
        }
    }

    private struct Settings: Encodable {
        let style: [String: String]
        let up: Int
        let holds: [String]
    }
}

/// A version of the slides, for the page to show.
struct SlidesFill: Encodable, Equatable {
    /// Which version.
    let version: Int
    /// The whole page in it.
    let text: String
    /// The words on the page's buttons. Without them nothing can be changed.
    let words: [String: String]?
}

/// What came of a change.
struct SlidesAnswer: Encodable, Equatable {
    /// What the page calls the change.
    var id: String?
    /// The version that holds it, or 0.
    var version = 0
    /// What to say about it on the page.
    var note: String?
    /// Whether it isn't saved, so the page shows again what is.
    var undo = false
}
