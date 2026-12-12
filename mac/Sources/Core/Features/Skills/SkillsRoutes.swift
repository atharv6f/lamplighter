// The skills and improvement area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.
//
// Each page needs the link and the watch, which keeps its reads current, and
// the capability of every call it makes. "Skills" lists the skills
// (`skills`) with the stage of each one being tried (`improvement`).
// "Improvement" makes only calls of `improvement`. The versions page lists
// the versions (`configs`) and goes back (`improvement`); the experiments
// page reads only the book (`experiments`).

/// The skills and improvement area's lines.
public enum SkillsRoutes {
    /// Its route lines.
    public static let lines: [RouteLine] = [
        RouteLine(
            route: .skills, screens: ["Skills"], needs: ["link", "watch", "skills", "improvement"]),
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
    public static let parts: [PartLine] = []
}
