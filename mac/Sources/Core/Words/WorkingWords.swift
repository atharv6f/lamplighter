// The playful line under a run at work: an emoji and a few words that change
// every few seconds, picked from a list for the kind of work under way. They
// are the app's own words, never the model's. A pick looks random to the
// owner, but it is worked out from the run and the time, so the same moment
// always draws the same line and a test can name it.

import Words

/// The kind of work a run is doing, which chooses the list a line is picked
/// from.
public enum WorkingTheme: String, Sendable, CaseIterable {
    /// Nothing more is known: the model is thinking.
    case thinking
    /// Searching files.
    case searching
    /// Reading a file.
    case reading
    /// Editing or writing a file.
    case editing
    /// Running a command.
    case running
    /// Reading a web page.
    case browsing
    /// A coding session's run.
    case coding
    /// A review of a pull request or a branch.
    case reviewing

    /// The theme of a step's label, when the label is one the app knows.
    public init?(label: String) {
        switch label {
        case "searched_files", "looked_into", "searched_mail", "searched_notion",
            "searched_slack", "searched_web", "searched_chats", "searched_artifacts":
            self = .searching
        case "read_file", "read_output", "loaded_skill", "read_email", "read_notion_page",
            "read_slack", "zoomed_image", "looked_at_page", "read_chat", "read_artifact",
            "asked_how_to_make":
            self = .reading
        case "edited_file", "wrote_file", "changed_artifact", "made_document", "changed_document",
            "made_slides", "changed_slides", "made_sheet", "changed_sheet", "made_page",
            "changed_page", "made_whiteboard", "changed_whiteboard":
            self = .editing
        case "ran_command", "ran_tests", "pushed_branch": self = .running
        case "read_web_page", "read_web_pages", "researched_web", "pressed_on_page":
            self = .browsing
        case "reviewed_change": self = .reviewing
        default: return nil
        }
    }
}

/// The words of the line under a run at work.
public enum WorkingWords {
    /// How long one line stays before the next is picked.
    public static let secondsPerLine = 4

    /// The line for a run at a moment: the same run, theme and moment always
    /// give the same line, and the next moment rarely does.
    public static func line(_ theme: WorkingTheme, run: String, second: Int) -> AppWords {
        let lines = lines(theme)
        let slot = max(second, 0) / secondsPerLine
        var index = pick(run, slot, from: lines.count)
        // Two slots in a row never show the same line.
        if slot > 0, index == pick(run, slot - 1, from: lines.count) {
            index = (index + 1) % lines.count
        }
        return lines[index]
    }

    /// How long the run has worked: "8s", "2m 05s", "1h 03m".
    public static func elapsed(seconds: Int) -> AppWords {
        let seconds = max(seconds, 0)
        if seconds < 60 {
            return "\(seconds)s"
        }
        if seconds < 3600 {
            return "\(seconds / 60)m \(AppWords(seconds % 60, digits: 2))s"
        }
        return "\(seconds / 3600)h \(AppWords(seconds % 3600 / 60, digits: 2))m"
    }

    /// Every line of a theme, in a fixed order.
    public static func lines(_ theme: WorkingTheme) -> [AppWords] {
        switch theme {
        case .thinking: thinking
        case .searching: searching
        case .reading: reading
        case .editing: editing
        case .running: running
        case .browsing: browsing
        case .coding: coding
        case .reviewing: reviewing
        }
    }

    /// FNV-1a over the run and the slot: the same on every Mac and every
    /// launch, unlike Swift's own hashing, which is seeded per process.
    private static func pick(_ run: String, _ slot: Int, from count: Int) -> Int {
        var hash: UInt64 = 0xcbf2_9ce4_8422_2325
        for byte in "\(run)#\(slot)".utf8 {
            hash ^= UInt64(byte)
            hash = hash &* 0x0000_0100_0000_01b3
        }
        return Int(hash % UInt64(count))
    }

    private static let thinking: [AppWords] = [
        "🤔 Thinking", "🧠 Big-brain mode", "💭 Pondering", "🌀 Mulling it over",
        "☕ Sipping coffee, thinking hard", "🧩 Fitting the pieces", "🔮 Consulting the crystal ball",
        "🐢 Slow is smooth, smooth is fast", "🎩 Pulling a rabbit out", "🧘 Finding inner peace",
        "🪄 Waving the wand", "🛸 Beaming up ideas", "🍳 Cooking something up",
        "🎲 Rolling for insight", "🧪 Mixing a fresh idea", "🐙 Thinking with all eight arms",
        "🦉 Getting wise about it", "🎧 In the zone", "🚀 Warming up the thrusters",
        "🌱 Letting the idea grow", "🧭 Finding north", "🔭 Looking far ahead",
        "🍝 Untangling the spaghetti", "🐝 Busy as a bee", "🎻 Tuning the strings",
        "🧶 Knitting thoughts together", "🌊 Riding the brainwave", "🕯️ Lighting the lamp",
        "🧙 Doing a little wizardry", "🐌 Thinking at snail-mail speed", "🎯 Taking aim",
        "🏗️ Building a plan", "🪐 Orbiting the problem", "🤹 Juggling ideas",
        "🦥 Pretending to be quick", "🐿️ Gathering thoughts like nuts",
        "🌮 Thinking on a full stomach",
        "📡 Picking up signals", "🧊 Keeping cool about it", "✨ Sprinkling some magic",
    ]

    private static let searching: [AppWords] = [
        "🔎 Rummaging through files", "🕵️ Following the clues", "🐕 Sniffing around",
        "🗺️ Reading the map", "🧲 Pulling out the good bits", "🪤 Setting a trap for the answer",
        "🔦 Poking in dark corners", "🐾 Tracking the trail", "📂 Flipping through folders",
        "🧐 Squinting at the results", "🎣 Fishing for matches", "⛏️ Digging deeper",
    ]

    private static let reading: [AppWords] = [
        "📖 Reading closely", "🤓 Nose in the file", "👓 Putting the glasses on",
        "📜 Unrolling the scroll", "🐛 Bookworm mode", "🧾 Reading the fine print",
        "🔍 Taking a closer look", "📚 Doing the homework", "☕ Reading with coffee",
        "🦉 Taking it all in", "🧠 Soaking it up", "📑 Turning the pages",
    ]

    private static let editing: [AppWords] = [
        "✍️ Scribbling", "🪡 Stitching it up", "🔧 Tightening the bolts",
        "🧹 Tidying up", "🎨 Adding a fresh coat", "✂️ Snip snip",
        "🧱 Laying the bricks", "📝 Making the changes", "🪛 Fixing it up",
        "🧽 Polishing", "🛠️ Handy work in progress", "🖋️ Choosing words carefully",
    ]

    private static let running: [AppWords] = [
        "🛠️ Tinkering", "⚙️ Turning the gears", "🏃 Running the thing",
        "🤖 Beep boop", "🧪 Running the experiment", "🔌 Plugging it in",
        "🚂 Full steam ahead", "⏳ Waiting on the machine", "🎛️ Twisting the knobs",
        "🔥 Firing it up", "💻 Typing furiously", "🧯 Hoping nothing catches fire",
    ]

    private static let browsing: [AppWords] = [
        "🌐 Surfing the web", "🏄 Catching a wave", "🕸️ Untangling the web",
        "🧭 Finding the way", "📰 Reading the page", "🐒 Swinging from link to link",
        "🛰️ Fetching from afar", "🌍 Going around the world", "🔗 Following the link",
        "🧳 Off on a little trip", "🍿 Skimming the good parts", "📡 Tuning in",
    ]

    private static let coding: [AppWords] = [
        "🧑‍💻 Hacking away", "🐛 Hunting bugs", "⌨️ Clacking keys",
        "🧩 Making it compile in my head", "🔨 Refactoring the universe", "🧬 Rewriting the DNA",
        "🍕 Coding on pizza power", "🌙 Night-owl coding", "🚧 Under construction",
        "🦆 Talking to the rubber duck", "📦 Shipping it soon", "🧠 Thinking in loops",
    ]

    private static let reviewing: [AppWords] = [
        "🔍 Reviewing every line", "🧐 Raising one eyebrow", "📋 Ticking the boxes",
        "🕵️ Looking for sneaky bugs", "✅ Checking twice", "🧑‍⚖️ Weighing it up",
        "🪞 Taking a hard look", "🔬 Under the microscope", "🗒️ Taking notes",
        "🐞 Spotting the bugs", "⚖️ Being fair about it", "👀 All eyes on the diff",
    ]
}
