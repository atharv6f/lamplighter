// The text of the page that shows slides. The same page is shown, presented
// and measured, so what the service is told is what is seen.

import LinkRecords

/// The text of the page that shows slides.
enum SlidesPage {
    /// The page's text, or nil when the parts are no slides.
    ///
    /// The slides stand in a shadow of their own, so their style can't change
    /// what the app draws round them. It names the shadow's root where the
    /// model wrote `:root`.
    static func text(_ parts: [ArtifactPart], look: ArtifactLook) -> String? {
        let slides = parts.filter { $0.kind == "slide" }.map { slide(of: $0, in: parts) }
        guard !slides.isEmpty, !slides.contains(nil) else { return nil }
        let style = parts.filter { $0.kind == "style" }.map { $0.body["css"]?.words ?? "" }
            .joined(separator: "\n").replacing(":root", with: ":host")
        return "<style>\(around)</style><div data-slides><template shadowrootmode=\"open\">"
            + "<style>\(plain):host{\(variables(of: look))}\(style)</style>"
            + slides.compactMap { $0 }.joined() + "</template></div>"
    }

    /// A slide's frame with each box in its place. A box whose place is gone
    /// comes at the end, as the service writes it.
    private static func slide(of part: ArtifactPart, in parts: [ArtifactPart]) -> String? {
        guard var frame = part.settings["frame"]?.words, frame.hasSuffix(end) else { return nil }
        frame = named(frame, part.id)
        for box in parts where box.parent == part.id {
            guard let html = box.body["html"]?.words else { return nil }
            let place = "<x-place name=\"\(box.settings["place"]?.words ?? "")\"></x-place>"
            let mark = SlidesWords.isUntouched(html) ? " data-untouched" : ""
            let drawn = named(html, box.id, mark)
            if let found = frame.firstRange(of: place) {
                frame.replaceSubrange(found, with: drawn)
            } else {
                frame = frame.dropLast(end.count) + drawn + end
            }
        }
        return frame
    }

    private static let end = "</section>"

    /// The element with the id of its part, by which a script finds it.
    private static func named(_ html: String, _ id: String, _ mark: String = "") -> String {
        guard html.hasPrefix("<"),
            let nameEnd = html.firstIndex(where: { $0 == ">" || $0 == " " })
        else { return html }
        return html[..<nameEnd] + " data-part=\"\(id)\"\(mark)" + html[nameEnd...]
    }

    /// The look as the variables every deck may use. A point on a slide is
    /// two of its pixels. The look's own name is free text, so it is left out.
    private static func variables(of look: ArtifactLook) -> String {
        """
        --page:\(look.pageColor);--text:\(look.textColor);--quiet:\(look.quietColor);\
        --accent:\(look.accentColor);--heading-font:"\(look.headingFont)";\
        --text-font:"\(look.textFont)";--heading-size:\(look.headingSize * 2)px;\
        --text-size:\(look.textSize * 2)px;--corners:\(look.corners * 2)px;
        """
    }

    /// What a slide looks like before its own style says more.
    private static let plain = """
        :host{display:block}\
        section{position:relative;box-sizing:border-box;width:1920px;height:1080px;\
        overflow:hidden;background:var(--page);color:var(--text);\
        font-family:var(--text-font),"Helvetica Neue",sans-serif;font-size:36px;line-height:1.35}\
        section *{box-sizing:border-box}\
        h1,h2,h3{font-family:var(--heading-font),"Helvetica Neue",sans-serif;font-weight:600;\
        line-height:1.1;margin:0}\
        h1{font-size:96px}h2{font-size:72px}h3{font-size:44px}p,ul,ol{margin:0}b{font-weight:700}\
        table{border-collapse:collapse}th{text-align:left}\
        x-chart{display:block;height:480px;color:var(--accent);font-size:30px}\
        [data-untouched]{visibility:var(--untouched,visible)!important}
        """

    /// The large slide and the row of small ones. Neither is there until the
    /// app's script makes them, so a page that is measured has only slides.
    /// Words that wait to be typed over show only there, where you can type:
    /// not when you present, and not in a file or a picture.
    private static let around = """
        html,body{height:100%;margin:0}\
        body:not(:has(main)),[data-presents] body{--untouched:hidden}\
        body:has(main){display:flex;flex-direction:column;overflow:hidden}\
        main{flex:1;min-height:0;position:relative;margin:28px 28px 0}\
        main>:first-child{position:absolute;left:50%;top:50%;width:1920px;height:1080px;contain:strict;\
        border-radius:20px;box-shadow:0 4px 56px rgba(33,31,28,.12)}\
        nav{display:flex;flex:none;gap:10px;justify-content:safe center;overflow-x:auto;\
        padding:28px}\
        nav button{flex:none;width:92px;height:52px;padding:0;border:0;border-radius:6px;\
        contain:strict;overflow:hidden;background:none;box-shadow:0 0 0 1px #e1ddd6}\
        nav button[aria-current=true]{box-shadow:0 0 0 2px #1e1c19}\
        nav button div{width:1920px;height:1080px;contain:strict;transform:scale(.0482);\
        transform-origin:0 0;pointer-events:none}\
        [data-presents] body{background:#000}[data-presents] nav{display:none}\
        [data-presents] main{margin:0}\
        [data-presents] main>:first-child{border-radius:0;box-shadow:none}
        """
}

extension Json {
    /// The text, when it is one.
    fileprivate var words: String? {
        guard case .string(let text) = self else { return nil }
        return text
    }
}
