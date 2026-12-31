// The app's script for the comments in an artifact's page. It tells which
// part the owner pressed, marks parts, and keeps the page's place when a new
// version is drawn. A page marks its parts with `data-part`, which holds the
// part's id.

/// The script for the comments.
enum CommentScript {
    /// Its name, which the app calls its functions by.
    static let name = "comments"

    // The page can give an element the name of a function of the document or
    // of a form, which then stands in its place. So each function is taken
    // from its own class, and never from the document or an element.
    // A page may also write itself anew, which runs this script once more.
    /// The script. The app calls:
    /// - `mark` with the marks as JSON: `pressed`, `working`, `changed`, and
    ///   `follow`, the part whose place it wants to hear of.
    /// - `show` with a part's id, to scroll to it.
    /// - `go` with what `scrolled` said, to scroll back there.
    static let source = #"""
        const attribute = 'data-lamplighter'
        const get = (from, name) =>
            node => Object.getOwnPropertyDescriptor(from.prototype, name).get.call(node)
        const act = (from, name) =>
            (node, ...given) => from.prototype[name].call(node, ...given)
        const textOf = get(Node, 'textContent'), rootOf = get(Document, 'documentElement')
        const isIn = get(Node, 'isConnected')
        // What the page hides is no name for a part.
        const seenText = node => node instanceof HTMLElement
            ? get(HTMLElement, 'innerText')(node) : textOf(node)
        const closest = act(Element, 'closest'), read = act(Element, 'getAttribute')
        const write = act(Element, 'setAttribute'), clear = act(Element, 'removeAttribute')
        const box = act(Element, 'getBoundingClientRect')
        const intoView = act(Element, 'scrollIntoView'), all = act(Document, 'querySelectorAll')
        const append = act(Node, 'appendChild'), make = act(Document, 'createElement')
        const shadowOf = get(Element, 'shadowRoot')
        const allIn = act(DocumentFragment, 'querySelectorAll')
        const copy = act(Node, 'cloneNode'), allUnder = act(Element, 'querySelectorAll')
        const setText = (node, text) =>
            Object.getOwnPropertyDescriptor(Node.prototype, 'textContent').set.call(node, text)
        const tell = said => say(JSON.stringify(said))

        const id = /^p-[0-9a-f]{12}$/
        // Slides stand in a shadow of their own, where the document doesn't look.
        const shadows = () =>
            [...all(document, '[data-slides]')].map(shadowOf).filter(Boolean)
        const everywhere = asked =>
            [...all(document, asked), ...shadows().flatMap(inside => [...allIn(inside, asked)])]
        const placed = part => id.test(part) ? everywhere(`[data-part="${part}"]`) : []
        const partAt = node => {
            const element = node instanceof Element ? node : node?.parentElement
            return element ? closest(element, '[data-part]') : null
        }

        // A press on something of the page's own is for the page.
        const itsOwn = 'a[href], button, input, select, textarea, summary, label, [role=button]'
        // A drawing has each line of its words by itself, or only says what it is.
        const drawnText = node => {
            const line = closest(node, 'text')
            return line ? textOf(line)
                : [...allUnder(node, 'figcaption, text')].map(textOf).join(' ') || textOf(node).trim()
                    || read(node, 'aria-label') || ''
        }
        const isDrawnFigure = node =>
            closest(node, 'figure') === node && allUnder(node, 'svg text').length > 0
        const nameOf = node =>
            (node instanceof SVGElement || isDrawnFigure(node) ? drawnText(node) : seenText(node)).trim().slice(0, 200)
        // The lines of a drawing stand apart, with nothing between them in the text.
        const linesApart = range => {
            const inside = range.cloneContents(), lines = [...allIn(inside, 'text')]
            for (const line of lines) setText(line, ` ${textOf(line)} `)
            return lines.length ? textOf(inside).replace(/\s+/g, ' ') : range.toString()
        }
        const wordsOf = range => range ? linesApart(range).trim().slice(0, 4000) : ''
        const picked = () => {
            const now = getSelection()
            return now?.rangeCount && !now.isCollapsed ? now.getRangeAt(0).cloneRange() : null
        }
        let began = null, letGoes = 0, stood = null
        addEventListener('mousedown', event => {
            stood = picked()
            // On slides a press chooses a thing to move. They call `press`.
            began = !lamplighter.slides && event.isTrusted && event.button === 0 && event.target instanceof Element
                ? started(event) : null
        }, true)
        // What is under the pointer is noted before the page hears of the
        // press, so that the page can't put another part in its place.
        const started = event => {
            const from = event.target, part = partAt(from)
            return {
                from, x: event.clientX, y: event.clientY,
                part: part ? read(part, 'data-part') : null, name: nameOf(part ?? from),
                again: event.detail > 1,
            }
        }
        const isFar = (start, event) =>
            Math.hypot(event.clientX - start.x, event.clientY - start.y) > 4
        // Also when it comes back to where it began.
        addEventListener('mousemove', event => {
            if (began && event.isTrusted && isFar(began, event)) began.far = true
        }, true)
        const isSame = (one, other) =>
            one.startContainer === other.startContainer && one.startOffset === other.startOffset
            && one.endContainer === other.endContainer && one.endOffset === other.endOffset
        addEventListener('mouseup', event => {
            const start = began
            began = null
            if (!event.isTrusted || !start) return
            const far = start.far || isFar(start, event)
            // A press on marked words clears them only once it is over. Words
            // that the page marks meanwhile are not the owner's. Nor are those
            // that stood marked before, which a page that takes the press for
            // itself leaves as they are.
            const now = picked(), range = now && stood && isSame(now, stood) ? null : now
            const words = wordsOf(range)
            const then = letGoes
            setTimeout(() => {
                if (letGoes === then)
                    pressed(start, far, words && wordsOf(picked()) === words ? range : null)
            })
        }, true)
        addEventListener('keydown', event => {
            if (event.isTrusted && event.key === 'Escape') tell({say: 'let_go'})
        }, true)

        // Who types in the part pressed changes it, and says nothing about it.
        addEventListener('beforeinput', event => {
            if (event.isTrusted && marks?.pressed) tell({say: 'let_go'})
        }, true)

        const tellPart = ({part, name}) => tell({say: 'pressed', press: {
            part, label: name, words: '', before: '', after: '',
        }})
        const pressed = (start, far, range) => {
            const words = wordsOf(range)
            if (!words) {
                // A pull that marked no words moved something of the page's own,
                // and the second press of two opens something to type in.
                if (!far && !start.again && !closest(start.from, itsOwn)) tellPart(start)
                return
            }
            const part = partAt(range.commonAncestorContainer) ?? partAt(start.from)
            const around = {before: '', after: ''}
            if (part) {
                const before = new Range(), after = new Range()
                before.setStart(part, 0)
                before.setEnd(range.startContainer, range.startOffset)
                after.selectNodeContents(part)
                after.setStart(range.endContainer, range.endOffset)
                around.before = before.toString().slice(-60)
                around.after = after.toString().slice(0, 60)
            }
            tell({say: 'pressed', press: {
                part: part ? read(part, 'data-part') : null,
                label: nameOf(part ?? start.from), words, ...around,
            }})
        }

        // One colour that reads on a light page and on a dark one.
        const look = make(document, 'style')
        setText(look, `
            [${attribute}] {
                background-color: rgb(74 134 146 / 0.2) !important;
                box-shadow: 0 0 0 4px rgb(74 134 146 / 0.2) !important;
                border-radius: 3px;
            }
            /* A drawing has no background, so its lines are drawn anew. */
            g[${attribute}] > :is(rect, path) { stroke: rgb(74 134 146) !important }
            g[${attribute}] > rect { stroke-width: 3 !important }
            g[${attribute}] > path { stroke-width: 2 !important }
            [${attribute}~=working] { animation: lamplighter-working 1.6s ease-in-out infinite }
            @keyframes lamplighter-working { 50% { opacity: 0.55 } }
            @media (prefers-reduced-motion: reduce) { [${attribute}] { animation: none } }`)

        // Slides and whiteboards show their parts in a way of their own, which
        // no scrolling reaches.
        const moving = lamplighter.stage ?? lamplighter.whiteboard
        let followed = null, lastTop
        const tellPlace = () => {
            const [first] = placed(followed)
            // On a slide that isn't shown it has no height.
            const at = first && box(first)
            const top = at?.height ? Math.round(at.top) : null
            if (top !== lastTop) tell({say: 'place', top})
            lastTop = top
        }
        let marks = null
        const draw = () => {
            const found = new Map()
            const note = (parts, word) => {
                for (const part of parts) for (const element of placed(part))
                    found.set(element, `${found.get(element) ?? ''} ${word}`.trim())
            }
            note(marks.changed, 'changed')
            note(marks.working, 'working')
            note(marks.pressed ? [marks.pressed] : [], 'pressed')
            for (const element of everywhere(`[${attribute}]`))
                if (!found.has(element)) clear(element, attribute)
            for (const [element, words] of found) write(element, attribute, words)
            const root = rootOf(document)
            if (root && !isIn(look)) append(root, look)
            for (const inside of shadows()) dress(inside)
            if (followed) tellPlace()
        }
        // A shadow takes no style from outside it, and tells nobody outside
        // when it changes.
        const looks = new Map()
        const dress = inside => {
            if (!looks.has(inside)) {
                looks.set(inside, copy(look, true))
                watcher.observe(inside, {childList: true, subtree: true})
            }
            if (!isIn(looks.get(inside))) append(inside, looks.get(inside))
        }
        const mark = text => {
            if (!marks) moving?.follow(() => { if (followed) tellPlace() })
            marks = JSON.parse(text)
            followed = marks.follow ?? null
            lastTop = undefined
            draw()
        }
        // A page may put new elements in place of the marked ones. One that
        // does so all the time is marked anew ten times a second at most.
        let redraws = false
        const watcher = new MutationObserver(() => {
            if (!marks || redraws) return
            redraws = true
            setTimeout(() => { redraws = false; draw() }, 100)
        })
        watcher.observe(document, {childList: true, subtree: true})
        tell({say: 'began'})

        // The page is told apart from a new version of itself by its parts:
        // the first one in view, and how far down it stands.
        let waits = false
        const moved = () => {
            waits = false
            if (followed) tellPlace()
            const first = [...all(document, '[data-part]')]
                .find(element => box(element).bottom > 0)
            const to = {y: Math.round(scrollY)}
            if (first) {
                to.part = read(first, 'data-part')
                to.top = Math.round(box(first).top)
            }
            tell({say: 'scrolled', to: JSON.stringify(to)})
        }
        const move = () => {
            if (!waits) { waits = true; setTimeout(moved, 100) }
        }
        addEventListener('scroll', move, true)
        // A page just drawn is given its size, which is no move of the owner's.
        addEventListener('resize', () => { if (followed) tellPlace() }, true)

        return {
            mark,
            // For another script of the app's own that knows what was pressed.
            press: from => {
                const part = partAt(from)
                tellPart({part: part && read(part, 'data-part'), name: nameOf(from)})
            },
            // For one that opens something to type in, before the first key.
            letGo: () => {
                // Also of a press that is still to be told.
                letGoes += 1
                tell({say: 'let_go'})
            },
            show: part => {
                moving?.reveal(part)
                const [first] = placed(part)
                if (first) intoView(first, {block: 'center'})
            },
            go: text => {
                const to = JSON.parse(text), [first] = placed(to.part)
                scrollTo(0, first ? scrollY + box(first).top - to.top : to.y)
            },
        }
        """#
}
