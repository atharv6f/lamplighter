// The style of a document's page, made from its look.

import LinkRecords

/// The style of a document's page.
enum DocumentStyle {
    /// The look's name is free text and stays out. Its colors and fonts are
    /// checked where the look is saved.
    static func text(_ look: ArtifactLook) -> String {
        let room =
            switch look.spacing {
            case .tight: 0.5
            case .airy: 1.2
            default: 0.8
            }
        // Under the title, each level is a smaller step above the text's size.
        let above = Double(max(look.headingSize - look.textSize, 0))
        let second = Double(look.textSize) + above * 0.4
        let third = Double(look.textSize) + above * 0.15
        // On paper a heading takes up a few lines more than it shows, or it could
        // be the last thing on a sheet: WebKit doesn't know `break-after:avoid`.
        // A picture's own block is laid out as a word is, since that is what WebKit
        // never parts. A sheet has 9 inches: a tall diagram leaves two for one
        // heading and three for more.
        let more = "section>:is(h1,h2,h3,h4)+:is(h1,h2,h3,h4)"
        return """
            :root{--page:\(look.pageColor);--text:\(look.textColor);--quiet:\(look.quietColor);\
            --accent:\(look.accentColor);--corners:\(look.corners)pt;\
            --line:color-mix(in srgb,var(--text) 12%,var(--page));\
            --shade:color-mix(in srgb,var(--text) 5%,var(--page))}
            *{box-sizing:border-box}
            body{margin:0;background:var(--page);color:var(--text);\
            font:\(look.textSize)pt/1.6 "\(look.textFont)",-apple-system,sans-serif;\
            overflow-wrap:break-word}
            main{white-space:pre-wrap;max-width:43em;margin:0 auto;padding:44px 28px 80px}
            h1,h2,h3,h4{font-family:"\(look.headingFont)",-apple-system,serif;font-weight:400;\
            line-height:1.25;margin:\(2 * room)em 0 \(room / 2)em;text-wrap:balance}
            h1{font-size:\(look.headingSize)pt;letter-spacing:-.01em}
            h2{font-size:\(second)pt}h3{font-size:\(third)pt}h4{font-size:1em;font-weight:600}
            main>:first-child{margin-top:0}
            p,blockquote,ul,ol,pre,.wide,figure{margin:0 0 \(room)em}
            ul,ol{padding-left:1.4em}
            li{margin-bottom:\(room / 3)em}
            li>ul,li>ol{margin:\(room / 3)em 0 0}
            a{color:var(--accent);text-underline-offset:2px}
            .number{cursor:pointer;border-bottom:1.5px solid var(--accent);border-radius:1px}
            .number:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
            .card{position:absolute;z-index:2;width:270px;padding:14px 18px;background:var(--page);\
            border:1px solid var(--line);border-radius:max(var(--corners),10px);\
            box-shadow:0 12px 32px -12px rgb(0 0 0/.3);font-size:.95em;line-height:1.45}
            .card :is(h2,p){margin:0;font:inherit}.card h2{font-weight:600}.card p{color:var(--quiet)}
            .card button{margin-top:6px;padding:0;border:0;background:none;color:var(--accent);\
            font:inherit;font-weight:600;cursor:pointer}
            .note{background:var(--shade);border-radius:max(var(--corners),6px);padding:12px 16px}
            blockquote{border-left:2px solid var(--line);padding-left:16px;color:var(--quiet)}
            hr{border:0;border-top:1px solid var(--line);margin:\(2 * room)em 0}
            code{font:.92em ui-monospace,monospace;background:var(--shade);border-radius:4px;\
            padding:.1em .3em}
            pre{background:var(--shade);border-radius:max(var(--corners),6px);padding:12px 16px;\
            overflow-x:auto}
            pre code{background:none;padding:0}
            .wide{overflow-x:auto}
            table{border-collapse:collapse;width:100%;font-size:.95em;line-height:1.45}
            th,td{text-align:left;vertical-align:top;padding:\(0.7 * room)em 1em \(0.7 * room)em 0;\
            border-bottom:1px solid var(--line)}
            th{font-weight:500;font-size:.92em;color:var(--quiet)}
            :is(th,td):last-child{padding-right:0}
            .right{text-align:right;font-variant-numeric:tabular-nums}.center{text-align:center}
            .box{list-style:none;position:relative}
            .tick{position:absolute;left:-1.5em;top:.25em;width:1.1em;height:1.1em;padding:0;\
            border:1.5px solid var(--quiet);border-radius:4px;background:none;cursor:pointer}
            .tick[aria-checked=true]{background:var(--accent);border-color:var(--accent)}
            .tick[aria-checked=true]::after{content:"";position:absolute;left:32%;top:8%;\
            width:28%;height:60%;border:solid var(--page);border-width:0 2px 2px 0;\
            transform:rotate(45deg)}
            main:focus{outline:none}
            aside{position:fixed;left:50%;bottom:20px;transform:translateX(-50%);\
            max-width:36em;padding:10px 16px;background:var(--text);color:var(--page);\
            border-radius:8px;font-size:.92em}
            .tab{color:var(--quiet);font-size:.9em}
            .why{color:var(--quiet);font-size:.9em}
            figure{margin:\(1.6 * room)em 0 \(1.8 * room)em}
            figure figcaption{font-weight:600;margin-bottom:.4em}
            figure svg{display:block;width:100%;height:auto;overflow:visible}
            figure text{font-size:12px;fill:var(--quiet)}
            figure .value{fill:var(--text);font-variant-numeric:tabular-nums}
            \(BoardDrawing.rules(BoardStyle(look), in: ".diagram"))
            .diagram svg{margin:0 auto}
            .key{display:flex;flex-wrap:wrap;gap:4px 18px;font-size:.88em;color:var(--quiet);\
            margin-bottom:.4em}
            .key svg{width:22px;height:10px;display:inline-block;margin-right:6px;\
            vertical-align:1px}
            .grid{stroke:var(--line);stroke-width:1}
            .s0{--c:var(--accent)}.s1{--c:var(--text)}\
            .s2{--c:color-mix(in srgb,var(--accent) 45%,var(--page))}\
            .s3{--c:color-mix(in srgb,var(--text) 45%,var(--page))}
            .bar{fill:var(--c)}
            .line{fill:none;stroke:var(--c);stroke-width:2;stroke-linejoin:round;\
            stroke-linecap:round}
            .s2.line,.s3.line{stroke-dasharray:2 5}
            .dot{fill:var(--c);stroke:var(--page);stroke-width:2}
            @media print{.why,.card{display:none}.number{border:0}main{max-width:none;padding:0}\
            section{display:inline-block;width:100%;vertical-align:top}\
            figure,tr,.note,li,h1,h2,h3,h4{break-inside:avoid}\
            section:first-child>:first-child{margin-top:0}\
            :is(h1,h2,h3,h4)::after{content:"";display:block;height:4em;margin-bottom:-4em}\
            .diagram svg{max-height:7in}\
            \(more)~.diagram svg{max-height:6in}\
            thead{display:table-header-group}}
            """
    }
}
