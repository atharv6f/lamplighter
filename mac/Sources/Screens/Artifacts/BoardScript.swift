// The app's own script in a whiteboard's page: it moves a box under the
// mouse and says where it was let go, takes the words you type on a part, and
// puts a new drawing in place.

/// The app's own script for a whiteboard.
enum BoardScript {
    static let name = "whiteboard"

    /// While a box moves, its arrows are plain lines to it. The app draws
    /// them properly once the box is let go. A part pressed twice has a field
    /// over its words, since a drawing's words can't be typed in. The page is
    /// the app's own drawing with every word escaped, so each element found is
    /// the app's.
    static let source = #"""
        // The box that is held: its elements, where its middle was, and where
        // the mouse took it.
        let held = null
        // The field that is typed in, the part it lies on, and the words that
        // stood there.
        let typed = null
        // A drawing that came meanwhile. In place at once, it would take the
        // box out of the hand, or the field away.
        let waiting = null

        const board = () => document.getElementById('board')
        // How far a box was dragged since it was drawn.
        const shiftOf = box => {
            const matrix = box.transform.baseVal.consolidate()?.matrix
            return {x: matrix?.e ?? 0, y: matrix?.f ?? 0}
        }
        const rectOf = box => {
            const rect = box.querySelector('rect')
            const [x, y, width, height] =
                ['x', 'y', 'width', 'height'].map(name => Number(rect.getAttribute(name)))
            const shift = shiftOf(box)
            return {x: x + shift.x + width / 2, y: y + shift.y + height / 2, width, height}
        }
        const boxOf = key => [...board().querySelectorAll('.box')].find(
            box => box.dataset.key === key)
        // The mouse in the drawing's own measure, whatever its size on screen.
        const at = event => new DOMPoint(event.clientX, event.clientY)
            .matrixTransform(board().getScreenCTM().inverse())

        // Where the line from the middle of a box to a point leaves the box.
        const edge = (box, to) => {
            const [x, y] = [to.x - box.x, to.y - box.y]
            const share = Math.min(
                box.width / 2 / Math.max(Math.abs(x), 0.01),
                box.height / 2 / Math.max(Math.abs(y), 0.01), 1)
            return `${box.x + x * share} ${box.y + y * share}`
        }

        const grab = (box, event) => {
            const key = box.dataset.key
            const nears = [...board().querySelectorAll('.near')]
            const arrows = [...board().querySelectorAll('.arrow')]
                .filter(arrow => [arrow.dataset.from, arrow.dataset.to].includes(key))
                .map(arrow => {
                    const isFrom = arrow.dataset.from === key
                    const other = boxOf(isFrom ? arrow.dataset.to : arrow.dataset.from)
                    const near = nears.find(each => each.dataset.part === arrow.dataset.part)
                    return {lines: [arrow.querySelector('path'), near], arrow, isFrom, other: rectOf(other)}
                })
            held = {
                box, arrows, rect: rectOf(box), shift: shiftOf(box), from: at(event), by: null,
                press: {x: event.clientX, y: event.clientY},
            }
        }

        const move = event => {
            const now = at(event)
            const [x, y] = [now.x - held.from.x, now.y - held.from.y]
            // A press that shakes a little is not a drag. It is one for the
            // comments, which measure it the same way.
            const {press} = held
            if (!held.by && Math.hypot(event.clientX - press.x, event.clientY - press.y) <= 4) return
            // Drawn last, so it passes over the others.
            if (!held.by) held.box.parentNode.append(held.box)
            held.by = {x, y}
            const rect = {...held.rect, x: held.rect.x + x, y: held.rect.y + y}
            held.box.setAttribute('transform', `translate(${held.shift.x + x} ${held.shift.y + y})`)
            for (const {lines, arrow, isFrom, other} of held.arrows) {
                const [start, end] = isFrom ? [rect, other] : [other, rect]
                const line = `M${edge(start, end)}L${edge(end, start)}`
                for (const path of lines) path?.setAttribute('d', line)
                for (const words of arrow.querySelectorAll('rect, text')) words.remove()
            }
        }

        const letGo = () => {
            const {box, by} = held
            const text = waiting
            held = waiting = null
            // The app answers a drag with a drawing of its own.
            if (by) say(JSON.stringify({moved: box.dataset.part, ...by}))
            else if (text) put(text)
        }

        // The most words the service keeps on each kind of part.
        const longest = {box: 200, group: 60, arrow: 60}
        const kindOf = element =>
            Object.keys(longest).find(kind => element.classList.contains(kind))
        // The part under a press. The wide line beside an arrow is the arrow.
        const partAt = target => {
            const part = target.closest?.('.movable [data-part]')?.dataset.part
            return part && [...board().querySelectorAll('g[data-part]')].find(
                element => element.dataset.part === part)
        }
        // Where the words of a part are on the screen, or would be.
        const wordsAt = element => {
            const kind = kindOf(element), scale = board().getScreenCTM().a
            const box = element.querySelector('rect')?.getBoundingClientRect()
            if (kind === 'box') return box
            if (kind === 'group') {
                const name = element.querySelector('text').getBoundingClientRect()
                return new DOMRect(name.left, name.top, box.width - (name.left - box.left), name.height)
            }
            const line = element.querySelector('path')
            const half = line.getPointAtLength(line.getTotalLength() / 2)
                .matrixTransform(line.getScreenCTM())
            const middle = box ? {x: box.left + box.width / 2, y: box.top + box.height / 2} : half
            const width = Math.max(box?.width ?? 0, 150 * scale)
            return new DOMRect(middle.x - width / 2, middle.y, width, 0)
        }
        const px = number => `${number}px`
        // Puts the field over the words. It grows both ways with them, so they
        // stay in the middle, as they are drawn.
        const lay = () => {
            const {field, element} = typed
            const at = wordsAt(element), scale = board().getScreenCTM().a
            const own = getComputedStyle(element)
            Object.assign(field.style, {
                fontFamily: own.fontFamily, fontSize: px(parseFloat(own.fontSize) * scale),
                width: px(at.width), height: '0', padding: `0 ${px(kindOf(element) === 'group' ? 0 : 6 * scale)}`,
            })
            const needs = field.scrollHeight, height = Math.max(needs, at.height)
            Object.assign(field.style, {
                height: px(height), paddingTop: px((height - needs) / 2),
                left: px(at.left + scrollX), top: px(at.top + at.height / 2 - height / 2 + scrollY),
            })
        }
        const type = element => {
            const kind = kindOf(element), field = document.createElement('textarea')
            const was = element.dataset.words
            const rect = kind === 'box' && element.querySelector('rect')
            const drawn = element.querySelector('text')
            field.value = was
            field.maxLength = longest[kind]
            field.rows = 1
            field.setAttribute('aria-label', element.getAttribute('aria-label') ?? was)
            Object.assign(field.style, {
                position: 'absolute', boxSizing: 'border-box', margin: '0', border: '0',
                resize: 'none', overflow: 'hidden', lineHeight: '1.35',
                outline: '2px solid rgb(74 134 146)', outlineOffset: '1px',
                borderRadius: rect ? px(rect.getAttribute('rx') * board().getScreenCTM().a) : '4px',
                textAlign: kind === 'group' ? 'left' : 'center',
                color: getComputedStyle(drawn ?? element).fill,
                background: rect
                    ? getComputedStyle(rect).fill
                    : getComputedStyle(document.documentElement).backgroundColor,
            })
            typed = {field, element, part: element.dataset.part, was, draft: null}
            document.querySelector('main').append(field)
            lay()
            field.focus()
            field.select()
            // The first press chose the part to write about.
            lamplighter.comments?.letGo()
        }
        const wordsIn = field => field.value.trim().replace(/\s+/g, ' ')
        const finish = isKept => {
            const {field, part, was, draft} = typed
            const text = wordsIn(field)
            clearTimeout(draft)
            typed = waiting = null
            // The app answers with a drawing, and until then the words stay.
            field.readOnly = true
            say(JSON.stringify(isKept && text !== was ? {typed: part, was, text} : {}))
        }
        const keepDraft = () => {
            typed.draft = null
            say(JSON.stringify({draft: typed.part, was: typed.was, text: wordsIn(typed.field)}))
        }

        const put = text => {
            const drawn = new DOMParser().parseFromString(text, 'text/html')
            document.querySelector('style').replaceWith(drawn.querySelector('style'))
            document.querySelector('main').replaceWith(drawn.querySelector('main'))
        }

        addEventListener('mousedown', event => {
            if (!event.isTrusted || event.button !== 0 || held) return
            if (typed) {
                if (event.target === typed.field) return
                finish(true)
            }
            const part = event.detail === 2 && partAt(event.target)
            if (part) {
                event.preventDefault()
                return type(part)
            }
            const box = event.target.closest('.movable .box')
            if (!box) return
            // Or the words the mouse passes would be selected.
            event.preventDefault()
            grab(box, event)
        }, true)
        addEventListener('mousemove', event => {
            if (!event.isTrusted || !held) return
            // The button was let go where the page couldn't see it.
            // `which` is the button this event itself tells of. `buttons` is what
            // the mouse holds by now, which may be later than the event.
            if (event.which === 1) move(event); else letGo()
        }, true)
        addEventListener('mouseup', event => {
            if (event.isTrusted && event.button === 0 && held) letGo()
        }, true)
        addEventListener('keydown', event => {
            // A key that ends a letter being put together is for that letter.
            if (!event.isTrusted || event.isComposing || event.keyCode === 229) return
            if (typed && (event.key === 'Enter' || event.key === 'Escape')) {
                event.preventDefault()
                return finish(event.key === 'Enter')
            }
            if (event.key !== 'Escape' || !held) return
            held = waiting = null
            say('{}')
        }, true)
        addEventListener('input', event => {
            if (!event.isTrusted || event.target !== typed?.field) return
            lay()
            // Not put off by the next key, so what is kept is never old.
            typed.draft ??= setTimeout(keepDraft, 200)
        }, true)
        // The keyboard went to something else, such as another app. An empty
        // field is then one you weren't done with, and it takes no box out.
        const keyboardLeft = () => {
            if (typed) finish(wordsIn(typed.field) !== '')
        }
        addEventListener('blur', event => {
            if (event.target === typed?.field) keyboardLeft()
        }, true)
        addEventListener('resize', () => { if (typed) lay() })

        return {
            keyboardLeft,
            // Puts another drawing in place, and keeps where the page is
            // scrolled to. The text is the app's own, with every word of the
            // board escaped, as the page's first text was.
            draw: text => {
                if (held || typed) waiting = text; else put(text)
            },
        }
        """#
}
