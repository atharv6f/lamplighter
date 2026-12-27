// An artifact whose page has a script of the app's own: what the page says
// goes to the service, and what came of it goes back to the page.

import LinkRecords

/// A function of a page's script, and the text it takes.
public struct ToldPage: Sendable, Equatable {
    /// The function's name.
    public let function: String
    /// The text it takes.
    public let text: String
}

/// An artifact while its page is open.
@MainActor public protocol ArtifactOnPage: AnyObject {
    /// The name of the page's script.
    static var scriptName: String { get }
    /// The page's script.
    static var script: String { get }
    /// Whether `filled` brings the look of a version too. Any other page is
    /// loaded anew when its look changes.
    static var fillsLook: Bool { get }
    /// The whole page for a version.
    func page(of shown: ShownArtifact) -> String
    /// The page shows this version from now on.
    func shows(_ shown: ShownArtifact)
    /// Has the page say what its version says.
    var filled: ToldPage { get }
    /// Does what the page's script says the owner did. It gives what to tell
    /// the page, or nil when there is nothing to tell.
    func hear(_ text: String) async -> ToldPage?
    /// The page is about to close.
    func leaves() async
}

extension ArtifactOnPage {
    /// Most pages have their look in the text they were loaded with.
    public static var fillsLook: Bool { false }
    /// Nothing is left to do on most pages.
    public func leaves() async {}
}
