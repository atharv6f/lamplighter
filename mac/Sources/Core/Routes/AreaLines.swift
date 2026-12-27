// Every area's lines, gathered once, so the window's gate and the fixture
// tests read the same list. An area adds its lines to its own file, never
// here.

/// Every area's route lines and part lines.
public let areaLines = RouteLines(
    routes: HomeRoutes.lines + ChatRoutes.lines + QuestionsRoutes.lines
        + ChatsInOrderRoutes.lines + ActivityRoutes.lines + DashboardRoutes.lines + JobsRoutes.lines
        + MemoryRoutes.lines + ConnectionsRoutes.lines + SkillsRoutes.lines
        + SettingsRoutes.lines + StatusRoutes.lines + SetUpRoutes.lines
        + MenuBarRoutes.lines + DeveloperRoutes.lines + SignedConfirmationRoutes.lines,
    parts: ChatRoutes.parts + QuestionsRoutes.parts + ChatsInOrderRoutes.parts
        + ActivityRoutes.parts + JobsRoutes.parts + MemoryRoutes.parts
        + ConnectionsRoutes.parts + SkillsRoutes.parts + SettingsRoutes.parts
        + StatusRoutes.parts + SetUpRoutes.parts + MenuBarRoutes.parts
        + DeveloperRoutes.parts + SignedConfirmationRoutes.parts + LinksRoutes.parts)
