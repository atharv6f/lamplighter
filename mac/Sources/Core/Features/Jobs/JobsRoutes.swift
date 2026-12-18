// The jobs area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.

/// The jobs area's lines.
public enum JobsRoutes {
    /// Its route lines. The list and a job's page need only `jobs`: they
    /// read the jobs and their occurrences, and run, pause and resume them,
    /// all offered with it. A failed run's tries come from its chat's
    /// timeline, offered with `sessions`, and are drawn only where it is.
    /// Edit and the check's link on a job's page are drawn only where their
    /// own routes open. A check is read and tried with `checks`; its page
    /// reads the job too, which names it. A rehearsal is
    /// offered with `rehearsal`.
    public static let lines: [RouteLine] = [
        RouteLine(route: .jobs, screens: ["Jobs"], needs: ["jobs"]),
        RouteLine(route: .job, screens: ["Job", "JobLive", "JobFailed"], needs: ["jobs"]),
        RouteLine(
            route: .jobEdit, screens: ["JobEdit", "JobMore", "JobUse"], needs: ["jobs", "job_edit"]),
        RouteLine(route: .jobRehearse, screens: ["JobRehearse"], needs: ["jobs", "rehearsal"]),
        RouteLine(route: .jobCheck, screens: ["JobCheck"], needs: ["jobs", "checks"]),
        RouteLine(
            route: .jobForm, screens: ["JobForm", "JobFormReview"], needs: ["jobs", "job_edit"]),
    ]
    /// Its part lines: "Set up a job" among the home page's starts, the
    /// home page's centre while it is chosen, its quiet line while private
    /// jobs wait, and in a chat a job's body on its card, the links to its
    /// draft by the card and the form above the composer. A chat that sets up
    /// a job asks the agent for one, which proposes it with its check for the
    /// owner's yes; it needs `jobs`, as the jobs it sets up do.
    public static let parts: [PartLine] = [
        setUpStartPart, setUpCentrePart, privateWaitingPart, cardBodyPart, draftLinksPart,
        formInsteadPart,
    ]

    /// "Set up a job" among the home page's starts.
    public static let setUpStartPart = PartLine(
        into: .home, kind: .homeStart, screens: [], needs: "jobs")

    /// The home page's quiet line while the model on this Mac does not
    /// answer and the paid model does the rest: private jobs wait.
    public static let privateWaitingPart = PartLine(
        into: .home, kind: .homeQuiet, screens: ["ModelDown"], needs: "jobs")

    /// The home page's centre while a job is being set up.
    public static let setUpCentrePart = PartLine(
        into: .home, kind: .homeCentre, screens: [], needs: "jobs")

    /// A job's body on its question's card in a chat: the job, its check
    /// and its first-look script.
    public static let cardBodyPart = PartLine(
        into: .chat, kind: .cardBody, screens: [], needs: "jobs")

    /// "Read the check it drafted" and "Change the details first" by the
    /// card of a question that proposes a job. Each opens the draft's page
    /// where the gate would open it.
    public static let draftLinksPart = PartLine(
        into: .chat, kind: .chatItem, screens: [], needs: "jobs")

    /// "Fill in a form instead" above the composer of a chat that sets up a
    /// job, while the agent's proposal waits. A screen is named by one line,
    /// so this line names the chat that sets up a job, "JobNew", for all
    /// three of its parts.
    public static let formInsteadPart = PartLine(
        into: .chat, kind: .chatAboveComposer, screens: ["JobNew"], needs: "jobs")

    /// The name of the home page's start that sets up a job, chosen by "Set
    /// up a job" there and by "New job" on the jobs page.
    public static let setUpStart = "jobs.setUp"
}
