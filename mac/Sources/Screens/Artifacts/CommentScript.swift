// The app's script for the comments in an artifact's page. It tells which
// part is under the pointer and which one the owner pressed, marks what has a
// comment and tells where that is, and keeps the page's place when a new
// version is drawn. A page marks its parts with `data-part`, which holds the
// part's id. One that a model wrote has none, and there each thing in it can be
// chosen by itself.

/// The script for the comments.
enum CommentScript {
    /// Its name, which the app calls its functions by.
    static let name = "comments"

    // The page can give an element the name of a function of the document or
    // of a form, which then stands in its place. So each function is taken
    // from its own class, and never from the document or an element.
    // A page may also write itself anew, which runs this script once more.
    /// The script. The app calls:
    /// - `mark` with the marks as JSON: `pressed` and `comments`, whose places it
    ///   then tells of by their keys, `changed`, and `hovers`, whether what is
    ///   under the pointer is told of.
    /// - `show` with one of those comments as JSON, to scroll to it.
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
        const textsIn = act(Document, 'createTreeWalker')
        const append = act(Node, 'appendChild'), make = act(Document, 'createElement')
        const shadowOf = get(Element, 'shadowRoot')
        const allIn = act(DocumentFragment, 'querySelectorAll')
        const copy = act(Node, 'cloneNode'), allUnder = act(Element, 'querySelectorAll')
        const setText = (node, text) =>
            Object.getOwnPropertyDescriptor(Node.prototype, 'textContent').set.call(node, text)
        const tell = said => say(JSON.stringify(said))

        // A part's id, or a cell's in a sheet: its row's and its column's.
        const id = /^p-[0-9a-f]{12}(\.p-[0-9a-f]{12})?$/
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

        // In a page with no parts a comment is on one thing in it: a heading, a
        // card, a button. What stands in a line belongs to what holds the line,
        // and a drawing is one thing.
        const inLine = /^(a|abbr|b|br|cite|code|em|i|mark|s|small|span|strong|sub|sup|time|u)$/
        const tagOf = node => get(Element, 'localName')(node)
        const above = get(Node, 'parentElement')
        const isBare = () => !everywhere('[data-part]').length
        const thingAt = node => {
            let element = node instanceof Element ? node : node && above(node)
            while (element && above(element) && (inLine.test(tagOf(element))
                || (element instanceof SVGElement && above(element) instanceof SVGElement)))
                element = above(element)
            return element && !/^(html|body)$/.test(tagOf(element)) ? element : null
        }
        // Where a thing stands: its place in each thing around it, from the page's
        // body or from the nearest element with a name of its own. The app takes
        // short names only, and no more than 400 letters.
        const plain = /^[a-zA-Z][\w-]{0,23}$/, tag = /^[a-z][a-z0-9-]{0,19}$/
        const step = node => {
            const name = tagOf(node)
            const same = [...get(Element, 'children')(above(node))].filter(each => tagOf(each) === name)
            return same.length > 1 ? `${name}:nth-of-type(${same.indexOf(node) + 1})` : name
        }
        const selectorOf = thing => {
            const steps = []
            for (let node = thing; node; node = above(node)) {
                if (!tag.test(tagOf(node))) return null
                if (tagOf(node) === 'body') { steps.unshift('body'); break }
                const id = read(node, 'id') ?? ''
                if (plain.test(id) && all(document, `#${id}`).length === 1) {
                    steps.unshift(`${tagOf(node)}#${id}`)
                    break
                }
                if (!above(node)) return null
                steps.unshift(step(node))
            }
            const at = steps.join(' > ')
            return at.length <= 400 && thingBy(at) === thing ? at : null
        }
        const thingBy = at => all(document, at)[0] ?? null

        // A press on something of the page's own is for the page. A number that
        // shows the rows behind it is one too.
        const itsOwn = 'a[href], button, input, select, textarea, summary, label, [role=button],'
            + ' [data-behind]'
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
            const from = event.target
            return {
                from, x: event.clientX, y: event.clientY, ...chosenAt(from),
                again: event.detail > 1,
            }
        }
        // What a comment made here is on.
        const chosenAt = from => {
            const part = partAt(from), thing = !part && isBare() ? thingAt(from) : null
            return {
                element: part ?? thing ?? from,
                part: part ? read(part, 'data-part') : null, at: thing && selectorOf(thing),
                name: part || thing ? nameOf(part ?? thing) : '',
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

        const asPress = ({part, at, name}) =>
            ({part, at: at ?? null, label: name, words: '', before: '', after: ''})
        // Where it is goes first, so that the field opens there at once.
        const tellPressed = (press, at) => {
            placesNow = {...placesNow, pressed: at.height ? corners(at) : undefined}
            tell({say: 'places', places: placesNow})
            tell({say: 'pressed', press})
        }
        const tellPart = chosen => tellPressed(asPress(chosen), box(chosen.element))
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
            const inside = part ?? (isBare() ? all(document, 'body')[0] : null)
            if (inside) {
                const before = new Range(), after = new Range()
                before.setStart(inside, 0)
                before.setEnd(range.startContainer, range.startOffset)
                after.selectNodeContents(inside)
                after.setStart(range.endContainer, range.endOffset)
                around.before = before.toString().slice(-60)
                around.after = after.toString().slice(0, 60)
            }
            tellPressed({
                part: part ? read(part, 'data-part') : null, at: null,
                label: part ? nameOf(part) : words, words, ...around,
            }, range.getBoundingClientRect())
        }

        // What is under the pointer is outlined, and the app draws the button for a
        // comment beside it.
        let over = null, leaves = 0
        const goOver = element => {
            if (element === over) return
            const chosen = element && chosenAt(element)
            // What can't be named takes no comment.
            if (chosen && !chosen.part && !chosen.at) return goOver(null)
            over = element
            clearTimeout(leaves)
            if (marks) draw()
            if (over) return tell({say: 'over', press: asPress(chosen), box: corners(box(over))})
            // The pointer may be on its way to that button.
            leaves = setTimeout(() => tell({say: 'over'}), 250)
        }
        addEventListener('mousemove', event => {
            if (!event.isTrusted || !marks?.hovers || event.buttons) return
            goOver(partAt(event.target) ?? (isBare() ? thingAt(event.target) : null))
        }, true)
        for (const kind of ['keydown', 'scroll', 'mousedown'])
            addEventListener(kind, () => goOver(null), true)
        // Out of the page.
        addEventListener('mouseout', event => { if (!event.relatedTarget) goOver(null) }, true)

        // Colours that read on a light page and on a dark one: one for what has a
        // comment, and one for what the owner chooses now.
        const look = make(document, 'style')
        setText(look, `
            [${attribute}~=comment], [${attribute}~=changed] {
                background-color: rgb(222 168 62 / 0.24) !important;
                box-shadow: 0 0 0 4px rgb(222 168 62 / 0.24) !important;
                border-radius: 3px;
            }
            [${attribute}~=pressed] {
                background-color: rgb(74 134 146 / 0.2) !important;
                box-shadow: 0 0 0 4px rgb(74 134 146 / 0.2) !important;
                border-radius: 3px;
            }
            [${attribute}~=over] {
                outline: 1.5px solid rgb(74 134 146 / 0.7) !important;
                outline-offset: 4px !important;
            }
            /* A drawing has no background, so its lines are drawn anew. */
            g:is([${attribute}~=comment], [${attribute}~=changed]) > :is(rect, path) {
                stroke: rgb(196 140 40) !important
            }
            g[${attribute}~=pressed] > :is(rect, path) { stroke: rgb(74 134 146) !important }
            g:is([${attribute}~=comment], [${attribute}~=changed], [${attribute}~=pressed]) > rect {
                stroke-width: 3 !important
            }
            g:is([${attribute}~=comment], [${attribute}~=changed], [${attribute}~=pressed]) > path {
                stroke-width: 2 !important
            }
            ::highlight(lamplighter-comment) { background-color: rgb(222 168 62 / 0.4) }
            ::highlight(lamplighter-pressed) { background-color: rgb(74 134 146 / 0.35) }
            [${attribute}~=working] { animation: lamplighter-working 1.6s ease-in-out infinite }
            @keyframes lamplighter-working { 50% { opacity: 0.55 } }
            @media (prefers-reduced-motion: reduce) { [${attribute}] { animation: none } }`)

        // Slides and whiteboards show their parts in a way of their own, which
        // no scrolling reaches.
        const moving = lamplighter.stage ?? lamplighter.whiteboard
        // Where the words of a comment stand now: of all the places that say them,
        // the one with the same words before and after.
        const rangeOf = (inside, {words, before, after}) => {
            const nodes = [], walk = textsIn(document, inside, NodeFilter.SHOW_TEXT)
            let text = ''
            while (walk.nextNode()) {
                nodes.push([text.length, walk.currentNode])
                text += textOf(walk.currentNode)
            }
            let best = -1, most = -1
            for (let at = text.indexOf(words); at >= 0; at = text.indexOf(words, at + 1)) {
                const isAfter = text.slice(Math.max(at - 80, 0), at).trimEnd().endsWith(before.trim())
                const isBefore = text.slice(at + words.length, at + words.length + 80).trimStart()
                    .startsWith(after.trim())
                if (isAfter + isBefore > most) [best, most] = [at, isAfter + isBefore]
            }
            if (best < 0) return null
            const range = new Range(), end = best + words.length
            const [from, first] = nodes.findLast(([start]) => start <= best)
            const [to, last] = nodes.findLast(([start]) => start < end)
            range.setStart(first, best - from)
            range.setEnd(last, end - to)
            return range
        }
        // What a mark is on: words, a thing in the page, or each element of a part.
        const spotOf = mark => {
            const elements = mark.at ? [thingBy(mark.at)].filter(Boolean) : placed(mark.part)
            const inside = elements[0]
                ?? (!mark.at && mark.words && isBare() ? all(document, 'body')[0] : null)
            const range = !mark.at && mark.words && inside ? rangeOf(inside, mark) : null
            return {elements, range}
        }

        const corners = at => [at.left, at.top, at.width, at.height].map(Math.round)
        let marks = null, spots = new Map(), told = '', placesNow = {}
        const tellPlaces = () => {
            // A version that loads out of sight has nothing to say yet.
            if (!marks) return
            const places = {}
            for (const [key, {elements, range}] of spots) {
                // On a slide that isn't shown it has no height.
                const at = range ? range.getBoundingClientRect() : elements[0] && box(elements[0])
                if (at?.height) places[key] = corners(at)
            }
            const now = JSON.stringify(places)
            if (now !== told) tell({say: 'places', places})
            told = now
            placesNow = places
        }
        const draw = () => {
            const found = new Map(), words = {comment: [], pressed: []}
            const note = (elements, word) => {
                for (const element of elements)
                    found.set(element, `${found.get(element) ?? ''} ${word}`.trim())
            }
            spots = new Map()
            for (const part of marks.changed) note(placed(part), 'changed')
            for (const mark of [...marks.comments, ...(marks.pressed ? [marks.pressed] : [])]) {
                const spot = spotOf(mark), kind = mark === marks.pressed ? 'pressed' : 'comment'
                spots.set(mark.key, spot)
                if (spot.range) words[kind].push(spot.range)
                else note(spot.elements, mark.isWorking ? `${kind} working` : kind)
            }
            if (over && isIn(over)) note([over], 'over')
            for (const element of everywhere(`[${attribute}]`))
                if (!found.has(element)) clear(element, attribute)
            for (const [element, said] of found)
                if (read(element, attribute) !== said) write(element, attribute, said)
            for (const [kind, ranges] of Object.entries(words))
                CSS.highlights.set(`lamplighter-${kind}`, new Highlight(...ranges))
            const root = rootOf(document)
            if (root && !isIn(look)) append(root, look)
            for (const inside of shadows()) dress(inside)
            tellPlaces()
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
            if (!marks) moving?.follow(tellPlaces)
            const before = JSON.stringify(marks?.pressed)
            marks = JSON.parse(text)
            told = ''
            // The app forgets what is under the pointer once a part is chosen, or let
            // go. The pointer may stay in it, so it is told of again.
            if (!marks.hovers || JSON.stringify(marks.pressed) !== before) over = null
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
            const first = [...all(document, '[data-part]')]
                .find(element => box(element).bottom > 0)
            const to = {y: Math.round(scrollY)}
            if (first) {
                to.part = read(first, 'data-part')
                to.top = Math.round(box(first).top)
            }
            tell({say: 'scrolled', to: JSON.stringify(to)})
        }
        let follows = false
        const move = () => {
            // The cards go along with the page, so they are told sooner.
            if (!follows) {
                follows = true
                setTimeout(() => { follows = false; tellPlaces() }, 16)
            }
            if (!waits) { waits = true; setTimeout(moved, 100) }
        }
        addEventListener('scroll', move, true)
        // A page just drawn is given its size, which is no move of the owner's.
        addEventListener('resize', tellPlaces, true)

        return {
            mark,
            // For another script of the app's own that knows what was pressed.
            press: from => {
                tellPart({...chosenAt(from), name: nameOf(from)})
            },
            // For one that opens something to type in, before the first key.
            letGo: () => {
                // Also of a press that is still to be told.
                letGoes += 1
                tell({say: 'let_go'})
            },
            show: text => {
                const mark = JSON.parse(text)
                if (mark.part) moving?.reveal(mark.part)
                const {elements: [first], range} = spotOf(mark)
                const element = first ?? (range && above(range.startContainer))
                if (element) intoView(element, {block: 'center'})
            },
            go: text => {
                const to = JSON.parse(text), [first] = placed(to.part)
                scrollTo(0, first ? scrollY + box(first).top - to.top : to.y)
            },
        }
        """#
}
