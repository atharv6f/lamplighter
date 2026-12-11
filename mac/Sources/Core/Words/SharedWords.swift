// The words for the lists of values every area shows: the service's state,
// as the lamp's line says it, a chat's permission mode, and the days of the
// week. Where the canvas draws words for a value, these are those words.

import LinkRecords
import Words

/// The words every area shows.
public enum SharedWords {
    /// The service's state, as the lamp's line says it. Not running and
    /// running carry more on the line (a time, the day's spend), which the
    /// lamp's own code adds.
    public static let serviceState = WordTable<ServiceState>([
        .notRunning: "Not running",
        .starting: "Starting",
        .reading: "Checking open runs",
        .serving: "Running",
        .safeMode: "Safe mode",
    ])

    /// A chat's permission mode, as its chip says it.
    public static let permissionMode = WordTable<PermissionMode>([
        .readOnly: "Read only",
        .ask: "Ask",
        .auto: "Auto",
    ])

    /// A day of the week, short.
    public static let weekday = WordTable<Weekday>([
        .mon: "Mon", .tue: "Tue", .wed: "Wed", .thu: "Thu", .fri: "Fri", .sat: "Sat", .sun: "Sun",
    ])

    /// A source's role: drawn by its band, never as words.
    public static let linkRole = WordTable<LinkRole>(
        neverShown: "The app draws a source by its own band, never by the role's name")
    /// A collection's name: the link's own, never shown.
    public static let collectionName = WordTable<CollectionName>(
        neverShown: "A name of the link's own, used to read; no screen shows it")
    /// A text's source: it sets how the text is drawn.
    public static let textSource = WordTable<TextSource>(
        neverShown: "A text's source sets how it is drawn, never words beside it")
}
