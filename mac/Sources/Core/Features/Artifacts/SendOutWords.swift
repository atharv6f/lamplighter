// The words of sending an artifact out: the menu, and how far a copy is.

import Foundation
import LinkRecords
import Words

/// The words of sending an artifact out.
public enum SendOutWords {
    /// The button, and the menu's name.
    public static let sendOrSave: AppWords = "Send or save"
    /// Over the places a copy can go.
    public static let sendTo: AppWords = "Send to"
    /// Over the apps on this Mac that open it.
    public static let openIn: AppWords = "Open in"
    /// Looks for what was changed in a copy.
    public static let look: AppWords = "Look for changes"
    /// Over the apps whose copies can be looked at.
    public static let lookIn: AppWords = "Look for changes in"
    /// While it looks.
    public static let looking: AppWords = "Looking for changes…"
    /// Under a copy whose changes come back.
    public static let comeBack: AppWords = "Changes you make there come back here."
    /// A look found none.
    public static let nothingNew: AppWords = "Nothing new there."
    /// A look found only a changed chart or diagram.
    public static let shownOnly: AppWords =
        "A chart or diagram was changed there. That stays there."
    /// Takes the picked changes in.
    public static let takeIn: AppWords = "Take them in"
    /// Lets all of them go.
    public static let leaveOut: AppWords = "Leave them out"
    /// Over what the document says now.
    public static let yours: AppWords = "Here now"
    /// A part that was changed in both.
    public static let both: AppWords = "You changed this here too."
    /// The copy could not be read.
    public static let notRead: AppWords = "The changes couldn't be read. Try again."
    /// Pages doesn't have the document open.
    public static let notOpen: AppWords = "Open the document in Pages first."
    /// Pages has two of the same name.
    public static let severalOpen: AppWords =
        "Two documents with this name are open in Pages. Close the other one."
    /// The owner or macOS doesn't let Pages be asked.
    public static let notAllowed: AppWords =
        "Your Mac doesn't let Lamplighter ask Pages. Turn it on in System Settings, under Privacy & Security, Automation."
    /// The app on this Mac did not open the copy.
    public static let couldNotOpen: AppWords = "The document couldn't be opened there."
    /// Over what the chat can make from it.
    public static let makeFrom: AppWords = "Make from this"
    /// Opens the Mac's own share menu.
    public static let share: AppWords = "Share…"
    /// The field for who an email goes to.
    public static let whoTo: AppWords = "Who to"
    /// In that field while it is empty.
    public static let whoToHint: AppWords = "Email address"
    /// Something in that field is no address.
    public static let notAnAddress: AppWords = "This isn't an email address:"
    /// Goes on from that field. The email is shown whole before it goes.
    public static let goOn: AppWords = "Continue"
    /// While the copy is made.
    public static let gettingReady: AppWords = "Getting it ready…"
    /// Sends it by the Mac's own email app instead.
    public static let useMail: AppWords = "Use my email app"
    /// No app on this Mac took the email.
    public static let noEmailApp: AppWords = "No email app is set up on this Mac."
    /// Leaves a send before anything was asked.
    public static let cancel: AppWords = "Cancel"
    /// Opens the copy in the browser.
    public static let open: AppWords = "Open"
    /// The artifact was changed after the copy was made.
    public static let changedSince: AppWords = "You have a newer version here."

    /// The app of a place, as its own company calls it.
    static func app(_ place: SendPlace) -> String? {
        switch place {
        case .googleDrive: "Google Drive"
        case .notion: "Notion"
        case .gmail: "Gmail"
        case .word: "Word"
        case .pages: "Pages"
        case .calendar: "Google Calendar"
        case .slack: "Slack"
        default: nil
        }
    }

    /// What a copy of an artifact becomes in a place, in the menu.
    static func name(of place: SendPlace, for type: ArtifactType) -> AppWords? {
        switch (place, type) {
        case (.googleDrive, .document): "Google Docs"
        case (.googleDrive, .sheet): "Google Sheets"
        case (.googleDrive, .slides): "Google Slides"
        case (.notion, .document): "Notion"
        case (.word, .document): "Word"
        case (.pages, .document): "Pages"
        case (.gmail, .document), (.gmail, .sheet), (.gmail, .slides): "Email"
        default: nil
        }
    }

    /// How far a copy is, on the line over the page.
    public static func line(
        _ send: ArtifactSend, of type: ArtifactType, now: Date, in zone: DrawingZone
    ) -> [MemoryPiece] {
        if type == .page { return lineOfAPage(send, now: now, in: zone) }
        let place = name(of: send.place, for: type) ?? "another app"
        switch send.state {
        case .starting, .asking: return [.words(gettingReady)]
        case .sending:
            return [
                .words(send.place == .gmail ? "Sending the email…" : "Sending it to " + place + "…")
            ]
        case .sent:
            let at = nearMoment(send.at.date, now: now, in: zone)
            if send.session == nil { return [.words("Opened in " + place + ", " + at)] }
            guard send.place == .gmail else { return [.words("In " + place + " since " + at)] }
            guard let to = send.to else { return [.words("Emailed, " + at)] }
            return [.words("Emailed "), .record(RecordText(to.text)), .words(", " + at)]
        case .takenBack:
            return [
                .words(
                    "The copy is in the trash of your "
                        + (send.place == .notion ? "Notion" : "Google Drive") + ".")
            ]
        case .notSent: return [.words("Nothing was sent.")]
        default: return [.words(unsure(send.place))]
        }
    }

    /// How far something is that a page's button proposed.
    private static func lineOfAPage(
        _ send: ArtifactSend, now: Date, in zone: DrawingZone
    ) -> [MemoryPiece] {
        let words = PageActWords(send.place)
        switch send.state {
        case .starting, .asking: return [.words(gettingReady)]
        case .sending: return [.words(words.doing)]
        case .sent:
            let at = ", " + nearMoment(send.at.date, now: now, in: zone)
            guard let to = send.to else { return [.words(words.done + at)] }
            return [.words("Emailed "), .record(RecordText(to.text)), .words(at)]
        case .takenBack: return [.words(words.undone)]
        case .notSent: return [.words(words.notDone)]
        default: return [.words(words.unsure)]
        }
    }

    /// How many changes came back, and from where.
    public static func changes(_ count: Int, in place: SendPlace) -> AppWords {
        let there = name(of: place, for: .document) ?? "another app"
        return "\(countWords(count)) " + (count == 1 ? "change made in " : "changes made in ")
            + there
    }

    /// Over what the copy says.
    public static func theirs(_ place: SendPlace) -> AppWords {
        "In " + (name(of: place, for: .document) ?? "another app")
    }

    /// When the copy was last changed.
    public static func saved(_ at: Time, now: Date, in zone: DrawingZone) -> AppWords {
        "Changed " + nearMoment(at.date, now: now, in: zone)
    }

    /// What was done to a part.
    public static func sort(_ change: CameBackChange) -> AppWords {
        switch change.sort {
        case .added: "New"
        case .removed: "Taken out"
        case .moved: "Moved"
        default: "Changed"
        }
    }

    private static func unsure(_ place: SendPlace) -> AppWords {
        switch place {
        case .gmail: "It may not have gone out. Look in Sent in Gmail."
        case .notion: "It may not have been added. Look in your Notion."
        default: "It may not have been made. Look in your Google Drive."
        }
    }

    /// What is said of a page's act in each app.
    private struct PageActWords {
        let doing: AppWords
        let done: AppWords
        let undone: AppWords
        let notDone: AppWords
        let unsure: AppWords

        init(_ place: SendPlace) {
            switch place {
            case .calendar:
                doing = "Adding the event…"
                done = "Event added"
                undone = "The event was deleted."
                notDone = "No event was added."
                unsure = "The event may not have been added. Look in Google Calendar."
            case .notion:
                doing = "Adding the page…"
                done = "Page added to Notion"
                undone = "The page is in the trash of your Notion."
                notDone = "No page was added."
                unsure = SendOutWords.unsure(.notion)
            case .slack:
                doing = "Sending the message…"
                done = "Message sent"
                undone = "The message was deleted."
                notDone = "Nothing was sent."
                unsure = "It may not have gone out. Look in Slack."
            default:
                doing = "Sending the email…"
                done = "Email sent"
                undone = "The email was deleted."
                notDone = "Nothing was sent."
                unsure = SendOutWords.unsure(.gmail)
            }
        }
    }

    /// What the chat is asked for when another kind is made from an artifact.
    static func make(_ type: ArtifactType, from tab: String?) -> String {
        let what = type == .slides ? "slides" : "a whiteboard"
        guard let tab else { return "Make \(what) from this." }
        return "Make \(what) from the tab “\(tab)” in this."
    }
}
