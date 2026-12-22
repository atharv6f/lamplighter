// The skills and improvement area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.
//
// Each page needs the link and the watch, which keeps its reads current, and
// the capability of every call it makes. "Skills" lists the skills
// (`skills`) with the stage of each one being tried (`improvement`).
// "Improvement" makes only calls of `improvement`. The versions page lists
// the versions (`configs`) and goes back (`improvement`); the experiments
// page reads only the book (`experiments`). A skill's page reads, saves and
// goes back on skills (`skills`) and starts a chat (`sessions`); writing a
// new one only saves a skill. A suggestion's page reads, tries, promotes and
// withdraws it, all calls of `improvement`. The start "New skill" draws the
// home page's centre and starts a chat, so it needs `sessions`. In a chat,
// the list over the composer reads the skills, the body on a question's
// card shows a skill to save, and the links and the control by that card
// open skills' pages and put a suggestion in use: each needs `skills`.

/// The skills and improvement area's lines.
public enum SkillsRoutes {
    /// Its route lines.
    public static let lines: [RouteLine] = [
        RouteLine(
            route: .skills, screens: ["Skills"], needs: ["link", "watch", "skills", "improvement"]),
        RouteLine(
            route: .skill, screens: ["Skill", "SkillEdit", "SkillUse"],
            needs: ["link", "watch", "skills", "sessions"]),
        RouteLine(route: .newSkill, screens: ["SkillWrite"], needs: ["link", "watch", "skills"]),
        RouteLine(
            route: .candidate, screens: ["Candidate", "CandidateWait"],
            needs: ["link", "watch", "improvement"]),
        RouteLine(
            route: .improvement, screens: ["Improvement", "ImprovementLocal"],
            needs: ["link", "watch", "improvement"]),
        RouteLine(
            route: .configs, screens: ["Configs"],
            needs: ["link", "watch", "configs", "improvement"]),
        RouteLine(
            route: .experiments, screens: ["Experiments"], needs: ["link", "watch", "experiments"]),
    ]
    /// Its part lines.
    public static let parts: [PartLine] = [
        newSkillStart, pickList, picked, homePickList, homePicked, cardBodyPart, byTheCard,
    ]

    /// The list of skills over a chat's composer, opened by "/".
    public static let pickList = PartLine(
        into: .chat, kind: .chatComposerList, screens: ["ChatSkillPick"], needs: "skills")

    /// The same list over the home page's composer, so a chat's first
    /// message can go with a skill too.
    public static let homePickList = PartLine(
        into: .home, kind: .homeComposerList, screens: [], needs: "skills")

    /// In the home page's composer, the skill picked for the first message.
    public static let homePicked = PartLine(
        into: .home, kind: .homeComposer, screens: [], needs: "skills")

    /// In the composer, the skill picked for the next message.
    public static let picked = PartLine(
        into: .chat, kind: .chatComposer, screens: [], needs: "skills")

    /// A skill's text on the card of the question that saves it. A screen is
    /// named by one line, so this line names the chat that makes a skill,
    /// "SkillNew", for the body and the links by the card.
    public static let cardBodyPart = PartLine(
        into: .chat, kind: .cardBody, screens: ["SkillNew"], needs: "skills")

    /// By that card: "Write it yourself", "All skills" and "Put it in use
    /// now, without a trial", which the scripted link's "SkillUnmeasured"
    /// presses.
    public static let byTheCard = PartLine(
        into: .chat, kind: .chatItem, screens: ["SkillUnmeasured"], needs: "skills")

    /// The start "New skill", drawn in the home page's centre while chosen.
    /// The canvas draws the chat after its first message, not the start, so
    /// it names no screen.
    public static let newSkillStart = PartLine(
        into: .home, kind: .homeCentre, screens: [], needs: "sessions")
}
