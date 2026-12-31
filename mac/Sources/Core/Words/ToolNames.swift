// The plain name of a tool, for owner pages, which never show a name from
// the code. Lamplighter's own tools have the app's fixed words; any other
// tool, such as a connector's, is named by its own name with its joining
// marks read as spaces, as "search_mail" is "Search mail". Developer pages
// may show the code's name beside these words.

import LinkRecords
import Words

/// A name as an owner page shows it.
public enum PlainName: Sendable, Equatable {
    /// The app's own words for it.
    case words(AppWords)
    /// Its own name read as words, in the plain look: it came over the link.
    case named(RecordText)
}

/// The plain names of tools.
public enum ToolNames {
    /// What a tool is called on an owner page: "Read a file", "Search mail".
    public static func name(_ tool: String) -> PlainName {
        if let fixed = ownWords(tool) { return .words(fixed) }
        return .named(RecordText(readable(tool)))
    }

    /// The app's words for one of Lamplighter's own tools; nil for any
    /// other tool.
    public static func ownWords(_ tool: String) -> AppWords? {
        ownTools.first { $0.tool == tool }?.words
    }

    /// Lamplighter's own tools whose words hold each word typed, in the
    /// table's order, so "fetch" finds "Fetch a web page". Nothing typed
    /// finds none.
    public static func ownTools(matching typed: String) -> [(tool: String, words: AppWords)] {
        let wanted = typed.lowercased().split(whereSeparator: \.isWhitespace)
        guard !wanted.isEmpty else { return [] }
        return ownTools.filter { own in
            let words = own.words.text.lowercased()
            return wanted.allSatisfy { words.contains($0) }
        }
    }

    /// What a call was given, by its name as words: "new_text" is "New text".
    public static func argument(_ name: String) -> RecordText {
        RecordText(name == "url" ? "URL" : readable(name))
    }

    /// A name from the code as words: its marks read as spaces, the first
    /// letter a capital. A connector's tool is named after its server, as
    /// "gmail__search_mail", so only the part after the last double
    /// underscore is the tool's own.
    static func readable(_ tool: String) -> String {
        let own = tool.components(separatedBy: "__").last ?? tool
        let words = own.split(whereSeparator: { $0 == "_" || $0 == "-" || $0 == "." })
            .joined(separator: " ")
        guard let first = words.first else { return tool }
        return first.uppercased() + words.dropFirst()
    }

    /// Lamplighter's own tools, by the name the model sees, in the order a
    /// list of them shows.
    private static let ownTools: [(tool: String, words: AppWords)] = [
        ("read_file", "Read a file"),
        ("search_files", "Search files"),
        ("read_output", "Read a command's output"),
        ("write_file", "Write a file"),
        ("edit_file", "Edit a file"),
        ("shell", "Run a command"),
        ("read_only_shell", "Run a command that changes nothing"),
        ("web_fetch", "Fetch a web page"),
        ("web_search", "Search the web"),
        ("read_pages", "Read web pages"),
        ("research_web", "Research on the web"),
        ("explore", "Look into a question"),
        ("review_change", "Review the change"),
        ("run_tests", "Run the tests"),
        ("push_branch", "Push the change to its branch"),
        ("connect_app", "Ask to connect an app"),
        ("load_skill", "Use a skill"),
        ("remember", "Remember a fact"),
        ("recall", "Look up a fact"),
        ("search_chats", "Search past chats"),
        ("read_chat", "Read a past chat"),
        ("make_artifact", "Make something to keep, such as a document"),
        ("read_artifact", "Read something made earlier"),
        ("change_artifact", "Change something made earlier"),
        ("find_artifacts", "Find something made earlier"),
        ("forget", "Forget a fact"),
        ("end_job", "Say how the job went"),
        ("propose_change", "Suggest a change to how Lamplighter works"),
        ("propose_job", "Set up a job"),
        ("set_reminder", "Set a reminder"),
        ("look_at_jobs", "Look at your jobs"),
        ("look_at_use", "Look at your usage"),
        ("change_job", "Change a job"),
        ("set_up_check", "Set up a check"),
        ("change_check", "Change a check"),
        ("run_job", "Run a job now"),
        ("propose_skill", "Suggest a new skill"),
        ("change_skill", "Change a skill"),
        ("open_folder", "Open a folder"),
        ("browser_open", "Open a page"),
        ("browser_follow", "Follow a link"),
        ("browser_back", "Go back a page"),
        ("browser_look", "Look at the page"),
        ("browser_find", "Find on the page"),
        ("browser_type", "Type into the page"),
        ("browser_press", "Press on the page"),
    ]
}

/// The plain name of a model: the label the settings file gives it to show,
/// such as "Qwen4 35B", or else its name in the settings read as words, as
/// "local" is "Local".
public func modelName(_ model: Model) -> RecordText {
    if let label = model.label, !label.isEmpty {
        return RecordText(label)
    }
    return RecordText(ToolNames.readable(model.name))
}

/// The plain name of a model that a record names by its name in the
/// settings: the label of the listed model of that name, or the name read as
/// words when no listed model has it.
public func modelName(_ name: String, among models: [Model]) -> RecordText {
    if let model = models.first(where: { $0.name == name }) {
        return modelName(model)
    }
    return RecordText(ToolNames.readable(name))
}
