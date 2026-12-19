// The phone settings page's words, as the canvas writes them, and the
// app's own for the page before a phone is paired, which the canvas does
// not draw.

import Words

/// The phone page's words.
public enum SetPhoneWords {
    /// The page's title.
    public static let title: AppWords = "Phone"
    /// The pairing's row.
    public static let telegram: AppWords = "Telegram"
    /// Under it, while a phone is paired.
    public static let paired: AppWords =
        "Paired. You can chat, answer questions and stop work from your phone."
    /// Under it, while no phone is paired.
    public static let notPaired: AppWords =
        "Not paired. Pair a phone to chat, answer questions and stop work from it."
    /// Under it, while no phone is paired and the bot's token is missing.
    public static let noToken: AppWords =
        "Not paired. The bot's token is not in your Mac's Keychain yet. "
        + "Add it under Privacy, Secrets, then pair."
    /// Under it, while a pairing is open, before the code.
    public static let sendCode: AppWords = "Send this code to the bot from your phone:"
    /// Under it, while a pairing is open, before the time left.
    public static let endsIn: AppWords = "It ends in"
    /// The link to the page that adds the bot's token, while it is missing.
    public static let addToken: AppWords = "Add the bot's token"
    /// The control that opens a pairing.
    public static let pair: AppWords = "Pair"
    /// The control that ends the pairing.
    public static let unpair: AppWords = "Unpair"
    /// The service's switch.
    public static let sendNotices: AppWords = "Send my phone what needs me"
    /// Under it.
    public static let sendNoticesDetail: AppWords =
        "Safe mode, a part that stopped answering, or a change that waits for you."
    /// The note under the card.
    public static let note: AppWords =
        "What is sent to your phone passes through Telegram's servers, and is listed "
        + "under Privacy with everything else that left this Mac. A private chat never "
        + "replies on the phone."
    /// After the note, while the service takes the phone's code.
    public static let strongerByCode: AppWords =
        "On the phone, the stronger confirmation is a four-digit code typed for that one "
        + "question."
    /// After the note, once the service takes only this Mac's signature.
    public static let strongerOnThisMacOnly: AppWords =
        "The stronger confirmation cannot be given on the phone: only this Mac's Touch ID "
        + "or password gives it."
}
