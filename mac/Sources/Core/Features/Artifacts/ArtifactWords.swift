// The words of an artifact: what it is, and those in its place when its page
// isn't there.

import LinkRecords
import Words

/// The words of an artifact.
public enum ArtifactWords {
    /// The walls round a page can't be put up on this Mac.
    public static let cannotShow: AppWords =
        "Lamplighter can't show this safely on this version of macOS."
    /// The page's program ended.
    public static let stopped: AppWords = "This page stopped working."
    /// The page couldn't be loaded, or the walls couldn't be checked.
    public static let couldNotOpen: AppWords = "Couldn't open this page."
    /// The artifact is of a kind that a newer version shows.
    public static let cannotShowYet: AppWords =
        "This version of Lamplighter can't show this yet."
    /// The artifact was deleted.
    public static let gone: AppWords = "This isn't here any more."
    /// What VoiceOver calls the field an artifact is renamed in.
    public static let title: AppWords = "Title"
    /// The artifact couldn't be read.
    public static let couldNotRead: AppWords = "Couldn't open this."
    /// What it is, on its card. Nil for a type this app doesn't know.
    public static func type(_ type: ArtifactType) -> AppWords? {
        switch type {
        case .document: "Document"
        case .slides: "Slides"
        case .sheet: "Sheet"
        case .page: "Page"
        case .whiteboard: "Whiteboard"
        default: nil
        }
    }

    /// Under its title on the card of an answer that changed it, in the words
    /// of the step that did: "Changed a sheet".
    public static func changed(_ type: ArtifactType) -> AppWords {
        artifactPhrases["changed_" + type.rawValue]?.doneOne ?? "Changed"
    }
    /// The button on that card.
    public static let open: AppWords = "Open"

    /// At the head of a chat that made some: "3 artifacts".
    public static func count(_ artifacts: Int) -> AppWords {
        countWords(artifacts) + (artifacts == 1 ? " artifact" : " artifacts")
    }

    /// What was typed isn't saved, since the same place was changed elsewhere.
    static let changedWhileTyping: AppWords =
        "This changed while you were typing. Your words are still here, but not saved yet."
    /// Both the owner and somebody else wrote the same words anew.
    static let bothWereKept: AppWords =
        "This changed while you were typing. What you typed stands right after it."
    /// A document's chart isn't written so that it can be drawn.
    static let chartCannotBeDrawn: AppWords = "This chart can't be drawn as it's written."
    /// A document's diagram isn't written so that it can be drawn.
    static let diagramCannotBeDrawn: AppWords = "This diagram can't be drawn as it's written."
    /// A box dragged on a whiteboard couldn't be saved in its new place.
    static func boxNotSaved(_ state: ActState) -> String {
        let back: AppWords = "The box went back."
        return whyNotSaved(state) + " " + back.text
    }
    /// The words of a box were all taken out while somebody else wrote others.
    static let changedSoStays: AppWords = "This changed while you were typing, so it's still here."
    /// Words typed on a whiteboard couldn't be saved. They are shown, since
    /// they would be lost otherwise.
    static func wordsNotSaved(_ why: String, _ typed: String) -> String {
        typed.isEmpty ? why : why + " You typed: “\(typed)”"
    }
    /// Why something the owner did to an artifact isn't saved.
    static func whyNotSaved(_ state: ActState) -> String {
        switch state {
        case .refused(let refused):
            refused.refusal?.message.text ?? ActWords.didNotWork.text + "."
        case .ended(.notSent): ActWords.notRunning.text
        default: ActWords.notConfirmed.text + "."
        }
    }
    /// The button and the menu of the files an artifact can be saved as.
    public static let saveAs: AppWords = "Save as"
    /// The tooltip of that button.
    public static let saveAsTip: AppWords = "Save a copy as a file on this Mac."
    /// The file couldn't be made.
    public static let couldNotMakeFile: AppWords = "Couldn't make this file just now."
    /// Loads the page again.
    public static let openAgain: AppWords = "Open again"

    /// What an artifact is. Nil for a kind this app does not know.
    static func kind(_ type: ArtifactType) -> AppWords? {
        switch type {
        case .document: "Document"
        case .slides: "Slides"
        case .sheet: "Sheet"
        case .page: "Page"
        case .whiteboard: "Whiteboard"
        default: nil
        }
    }
}
