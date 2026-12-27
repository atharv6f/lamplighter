// The part lines about things linked in a chat. Each needs the capability
// `links`: an older service neither finds them nor takes them in a message.

/// The lines of what is linked in a chat.
public enum LinksRoutes {
    /// Its part lines.
    public static let parts = [pickList, homePickList, menuEntries]

    /// The list over a chat's composer, opened by "@".
    public static let pickList = PartLine(
        into: .chat, kind: .chatComposerList, screens: [], needs: capability)
    /// The same list over the home page's composer.
    public static let homePickList = PartLine(
        into: .home, kind: .homeComposerList, screens: [], needs: capability)
    /// "Use in a new chat" and "Copy link" in a chat's menu.
    public static let menuEntries = PartLine(
        into: .chat, kind: .chatMenu, screens: [], needs: capability)

    /// What the service offers when it knows links.
    public static let capability = "links"
}
