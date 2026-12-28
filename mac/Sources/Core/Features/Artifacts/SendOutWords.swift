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
        case (.gmail, .document), (.gmail, .sheet), (.gmail, .slides): "Email"
        default: nil
        }
    }

    /// How far a copy is, on the line over the page.
    public static func line(
        _ send: ArtifactSend, of type: ArtifactType, now: Date, in zone: DrawingZone
    ) -> [MemoryPiece] {
        let place = name(of: send.place, for: type) ?? "another app"
        switch send.state {
        case .starting, .asking: return [.words(gettingReady)]
        case .sending:
            return [
                .words(send.place == .gmail ? "Sending the email…" : "Sending it to " + place + "…")
            ]
        case .sent:
            let at = nearMoment(send.at.date, now: now, in: zone)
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

    private static func unsure(_ place: SendPlace) -> AppWords {
        switch place {
        case .gmail: "It may not have gone out. Look in Sent in Gmail."
        case .notion: "It may not have been added. Look in your Notion."
        default: "It may not have been made. Look in your Google Drive."
        }
    }

    /// What the chat is asked for when another kind is made from an artifact.
    static func make(_ type: ArtifactType) -> AppWords {
        type == .slides ? "Make slides from this." : "Make a whiteboard from this."
    }
}
