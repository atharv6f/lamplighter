// The app's own script in a whiteboard's page: it lets you look round the
// board, takes what you do with the mouse and the keyboard, and puts each new
// drawing of the app's in place.

/// The app's own script for a whiteboard.
enum BoardScript {
    static let name = "whiteboard"

    /// The script only says what you did. The app works out what comes of it
    /// and draws the board anew. The page is the app's own drawing with every
    /// word escaped, so each element found is the app's.
    static let source = #"""
        const board = () => document.getElementById('board')
        // Everything on the board, in the board's own measure. A board that is only
        // looked at has none, and nothing here does anything to it.
        const view = () => document.getElementById('view')
        const tool = id => document.getElementById(id)
        const make = (name, looks) => {
            const element = document.createElementNS('http://www.w3.org/2000/svg', name)
            for (const [key, value] of Object.entries(looks)) element.setAttribute(key, value)
            return element
        }
        const tell = said => {
            isGoneBack = said.do === 'undo' || said.do === 'redo'
            say(JSON.stringify(said))
        }

        // What you look at: how far the board is moved and how large it is shown.
        let looks = null
        // Whether all of it is shown. Then it stays so when the window changes.
        let isAllShown = true
        // Whether the next drawing is to be shown whole, as after "Tidy up".
        let isShownWhole = false
        // Whether the last thing you did was "Undo" or "Redo". Its drawing may come
        // after another one, so this holds until you do something else.
        let isGoneBack = false
        // The tool in the hand, the form that "Shape" draws, and what is picked.
        let inHand = 'pick', shape = 'box', picked = new Set()
        // What the mouse is doing: a function for each move, one for its end, and one
        // that takes it all back.
        let hand = null
        // The field that is typed in, what it lies on, and the words that stood there.
        let typed = null
        // A drawing that came meanwhile. In place at once, it would take the box out
        // of the hand, or the field away.
        let waiting = null
        let follower = null

        // Where things are.

        const pointAt = event => {
            const from = board().getBoundingClientRect()
            return {
                x: (event.clientX - from.left - looks.x) / looks.scale,
                y: (event.clientY - from.top - looks.y) / looks.scale,
            }
        }
        const numbers = text => text.split(' ').map(Number)
        const things = () => [...view().querySelectorAll('g[data-ref]')]
        const thing = ref => things().find(each => each.dataset.ref === ref)
        const isBox = element => element?.classList.contains('box')
        const boxes = () => things().filter(isBox)
        const placeOf = element => {
            const [x, y, width, height] = numbers(element.dataset.place)
            return {x, y, width, height}
        }
        const middleOf = place => ({x: place.x + place.width / 2, y: place.y + place.height / 2})
        // A line has no place of its own, only the rectangle round what is drawn.
        const roundOf = element => {
            if (isBox(element)) return placeOf(element)
            const {x, y, width, height} = element.querySelector('path:not(.near)').getBBox()
            return {x, y, width, height}
        }
        const meets = (one, other) =>
            one.x < other.x + other.width && other.x < one.x + one.width
            && one.y < other.y + other.height && other.y < one.y + one.height
        const round = places => {
            const left = Math.min(...places.map(each => each.x)), top = Math.min(...places.map(each => each.y))
            return {
                x: left, y: top,
                width: Math.max(...places.map(each => each.x + each.width)) - left,
                height: Math.max(...places.map(each => each.y + each.height)) - top,
            }
        }
        // The thing under a press. The wide line beside an arrow is the arrow.
        const under = target => {
            const ref = target.closest?.('#view [data-ref]')?.dataset.ref
            return ref ? thing(ref) : null
        }

        // Looking at the board.

        const wear = () => {
            const {x, y, scale} = looks
            for (const part of [view(), over])
                part.setAttribute('transform', `translate(${x} ${y}) scale(${scale})`)
            Object.assign(board().style, {
                backgroundSize: `${24 * scale}px ${24 * scale}px`, backgroundPosition: `${x}px ${y}px`,
            })
            tool('foot').querySelector('[data-zoom=all]').textContent = `${Math.round(scale * 100)}%`
            drawOver()
            if (typed) lay()
            follower?.()
        }
        const between = (least, number, most) => Math.min(Math.max(number, least), most)
        const showAll = () => {
            const {width, height} = board().getBoundingClientRect()
            if (!width || !height) return
            const [x, y, wide, high] = numbers(view().dataset.frame)
            // The tools stand at the left and at the foot.
            const [left, foot, edge] = [80, 72, 24]
            const isEmpty = !things().length
            const scale = isEmpty ? 1 : between(0.2, Math.min(
                (width - left - edge) / wide, (height - foot - edge) / high), 1.25)
            looks = {
                scale,
                x: left + (width - left - edge - wide * scale) / 2 - x * scale,
                y: edge + (height - foot - edge - high * scale) / 2 - y * scale,
            }
            isAllShown = true
            wear()
        }
        // Shows the board larger or smaller, and keeps one point of the window where
        // it is.
        const zoom = (times, at) => {
            const from = board().getBoundingClientRect()
            const point = at
                ? {x: at.clientX - from.left, y: at.clientY - from.top}
                : {x: from.width / 2, y: from.height / 2}
            const scale = between(0.2, looks.scale * times, 4), change = scale / looks.scale
            looks = {
                scale, x: point.x - (point.x - looks.x) * change, y: point.y - (point.y - looks.y) * change,
            }
            isAllShown = false
            wear()
        }
        const pan = (x, y) => {
            looks = {...looks, x: looks.x + x, y: looks.y + y}
            isAllShown = false
            wear()
        }

        // What is picked, and the bar over it. All of it is drawn in a layer of its
        // own, which lies over the board and keeps one size on the screen.

        const over = make('g', {id: 'over'})
        const markAt = (place, name, extra = 0) => make('rect', {
            class: name, x: place.x - extra, y: place.y - extra,
            width: place.width + 2 * extra, height: place.height + 2 * extra,
        })
        const dotsOf = place => {
            const away = 14 / looks.scale, middle = middleOf(place)
            return [
                [middle.x, place.y - away], [place.x + place.width + away, middle.y],
                [middle.x, place.y + place.height + away], [place.x - away, middle.y],
            ]
        }
        const pickedThings = () => things().filter(each => picked.has(each.dataset.ref))
        const drawOver = (...more) => {
            const marked = pickedThings(), own = marked.filter(isBox)
            for (const each of things()) each.classList.toggle('picked', picked.has(each.dataset.ref))
            over.replaceChildren(...more)
            // The lines keep their width at every size.
            const unit = 1 / looks.scale
            over.style.strokeWidth = `${unit}px`
            for (const each of more) each.style.strokeWidth = `${(each.classList.contains('line') ? 2.4 : 1) * unit}px`
            if (!typed) for (const each of own) {
                const mark = markAt(placeOf(each), 'mark', 4 * unit)
                mark.style.strokeWidth = `${1.5 * unit}px`
                over.append(mark)
            }
            if (own.length === 1 && marked.length === 1 && !hand && !typed) {
                const place = placeOf(own[0])
                for (const [x, y] of dotsOf(place)) over.append(make('circle', {
                    'data-dot': '', cx: x, cy: y, r: 6 * unit, 'stroke-width': 2 * unit,
                    style: `stroke-width: ${2 * unit}px`,
                }))
                over.append(make('rect', {
                    'data-size': '', x: place.x + place.width - unit, y: place.y + place.height - unit,
                    width: 10 * unit, height: 10 * unit, rx: 2 * unit, style: `stroke-width: ${1.5 * unit}px`,
                }))
            }
            placeBar(marked, own)
        }
        const placeBar = (marked, own) => {
            const bar = tool('bar'), groups = new Set(own.map(each => each.dataset.group ?? ''))
            const isGrouped = own.length > 0 && !groups.has('')
            bar.hidden = !marked.length || !!hand || !!typed
            if (bar.hidden) return
            const shows = {
                boxes: own.length > 0, several: own.length > 1, grouped: isGrouped,
                copies: marked.some(each => !each.classList.contains('arrow')),
            }
            for (const part of bar.querySelectorAll('[data-for]')) part.hidden = !shows[part.dataset.for]
            bar.querySelector('[data-do=group]').hidden = isGrouped && groups.size === 1
            const from = board().getBoundingClientRect(), size = bar.getBoundingClientRect()
            // Over a group that is picked whole, the bar leaves its name free.
            const names = [...view().querySelectorAll('.group')].filter(each => groups.has(each.dataset.ref.slice(6)))
                .map(each => each.getBBox())
            const all = round([...marked.map(roundOf), ...(isGrouped ? names : [])])
            const top = all.y * looks.scale + looks.y, foot = (all.y + all.height) * looks.scale + looks.y
            const above = top - size.height - 24
            Object.assign(bar.style, {
                left: `${between(76, all.x * looks.scale + looks.x, Math.max(from.width - size.width - 12, 76))}px`,
                top: `${between(8, above > 8 ? above : foot + 26, from.height - size.height - 72)}px`,
            })
        }
        const pick = refs => {
            picked = new Set(refs)
            drawOver()
        }

        const take = (name, form) => {
            if (form) shape = form
            inHand = name
            board().parentNode.classList.toggle('draws', name !== 'pick')
            for (const button of tool('rail').children)
                button.setAttribute('aria-pressed', String(button.dataset.tool === name))
            tool('shapes').hidden = true
            if (name === 'shape') {
                const icon = tool('shapes').querySelector(`[data-shape=${shape}] path`).getAttribute('d')
                tool('rail').querySelector('[data-tool=shape] path').setAttribute('d', icon)
            }
            if (name !== 'pick') pick([])
        }

        // What the mouse does. Each of these gives what is done at a move and at the
        // end. A press that shakes a little is none of them. It is one for the
        // comments, which measure it the same way.

        const far = (event, press) => Math.hypot(event.clientX - press.clientX, event.clientY - press.clientY) > 4
        const hold = (press, moves, ends, first = () => {}) => {
            let isFar = false
            hand = {
                move: event => {
                    if (!isFar && !far(event, press)) return
                    isFar = true
                    moves(pointAt(event), event)
                },
                end: event => {
                    hand = null
                    isFar ? ends(pointAt(event), event) : first(event)
                    drawOver()
                    letIn()
                },
                // The board is as the app drew it last.
                callOff: () => {
                    hand = null
                    tell({})
                },
            }
        }
        // While the mouse is down no drawing takes the place of the one in the hand.
        const letIn = () => {
            // Nor while you type on what the mouse just drew.
            if (typed) return
            const text = waiting
            waiting = null
            if (text) put(text)
        }

        // Where the line from the middle of a box to a point leaves the box.
        const edge = (place, to) => {
            const from = middleOf(place), [x, y] = [to.x - from.x, to.y - from.y]
            const share = Math.min(
                place.width / 2 / Math.max(Math.abs(x), 0.01),
                place.height / 2 / Math.max(Math.abs(y), 0.01), 1)
            return `${from.x + x * share} ${from.y + y * share}`
        }
        const lineBetween = (one, other) =>
            `M${edge(one, middleOf(other))}L${edge(other, middleOf(one))}`

        // Where the arrows of moved boxes run meanwhile: plain lines, which the app
        // draws properly once the boxes are let go.
        const pull = places => {
            const placeNow = ref => places.get(ref) ?? placeOf(thing(ref))
            for (const arrow of view().querySelectorAll('.arrow')) {
                const {from, to, ref} = arrow.dataset
                if (!places.has(from) && !places.has(to)) continue
                const line = lineBetween(placeNow(from), placeNow(to))
                arrow.querySelector('path').setAttribute('d', line)
                for (const near of view().querySelectorAll('.near'))
                    if (near.dataset.ref === ref) near.setAttribute('d', line)
                for (const words of arrow.querySelectorAll('rect, text')) words.remove()
            }
        }
        const shiftOf = element => {
            const [x, y] = numbers(element.dataset.shift)
            return {x, y}
        }
        const move = (press, refs, first) => {
            const start = pointAt(press)
            let by = {x: 0, y: 0}
            const moved = refs.map(thing).filter(each => each && !each.classList.contains('arrow'))
            const whole = [...view().querySelectorAll('.group')].filter(group => {
                const held = boxes().filter(each => each.dataset.group === group.dataset.ref.slice(6))
                return held.length && held.every(each => refs.includes(each.dataset.ref))
            })
            const placeNow = each => {
                const place = placeOf(each)
                return {...place, x: place.x + by.x, y: place.y + by.y}
            }
            hold(press, now => {
                by = {x: now.x - start.x, y: now.y - start.y}
                for (const each of [...moved, ...whole])
                    each.setAttribute('transform', `translate(${by.x} ${by.y})`)
                pull(new Map(moved.filter(isBox).map(each => [each.dataset.ref, placeNow(each)])))
                over.replaceChildren()
                tool('bar').hidden = true
            }, () => {
                tell({do: 'place', at: Object.fromEntries(moved.map(each => {
                    if (!isBox(each)) {
                        const shift = shiftOf(each)
                        return [each.dataset.ref, [shift.x + by.x, shift.y + by.y]]
                    }
                    const {x, y, width, height} = placeNow(each)
                    return [each.dataset.ref, [x, y, width, height]]
                }))})
            }, first)
        }
        const resize = (press, element) => {
            const place = placeOf(element), start = pointAt(press)
            const sized = now => ({
                ...place, width: between(40, place.width + now.x - start.x, 4000),
                height: between(28, place.height + now.y - start.y, 4000),
            })
            hold(press, now => {
                const size = sized(now)
                element.setAttribute('transform',
                    `translate(${place.x} ${place.y}) scale(${size.width / place.width} ${size.height / place.height}) translate(${-place.x} ${-place.y})`)
                pull(new Map([[element.dataset.ref, size]]))
                over.replaceChildren(markAt(size, 'mark'))
            }, now => {
                const {x, y, width, height} = sized(now)
                tell({do: 'place', at: {[element.dataset.ref]: [x, y, width, height]}})
            })
        }
        // An arrow from a box to the one it is let go over, or to a new box where
        // there is none.
        const wire = (press, element) => {
            const from = placeOf(element), ref = element.dataset.ref
            const target = event => {
                const [found] = document.elementsFromPoint(event.clientX, event.clientY).map(under).filter(isBox)
                return found && found !== element ? found : null
            }
            pick([])
            hold(press, (now, event) => {
                const to = target(event)
                const place = to ? placeOf(to) : {...now, width: 0, height: 0}
                drawOver(make('path', {class: 'line', d: lineBetween(from, place)}),
                    ...(to ? [markAt(place, 'mark', 4)] : []))
            }, (now, event) => {
                const to = target(event)
                take('pick')
                if (to) return tell({do: 'join', from: ref, to: to.dataset.ref})
                typeNew('box', standard('box', now), ref)
            })
        }
        // A new thing in the size the mouse draws it, or in the standard one where it
        // is only pressed. A press that slips a little is no drawing.
        const outline = (press, form) => {
            const start = pointAt(press)
            const area = now => {
                const width = between(40, Math.abs(now.x - start.x), 4000)
                const height = between(28, Math.abs(now.y - start.y), 4000)
                return {
                    x: now.x < start.x ? start.x - width : start.x,
                    y: now.y < start.y ? start.y - height : start.y, width, height,
                }
            }
            const isDrawn = now => Math.abs(now.x - start.x) >= 40 || Math.abs(now.y - start.y) >= 28
            const draw = place => {
                take('pick')
                typeNew(form, place)
            }
            hold(press, now => drawOver(...(isDrawn(now) ? [markAt(area(now), 'area')] : [])),
                now => draw(isDrawn(now) ? area(now) : standard(form, start)),
                () => draw(standard(form, start)))
        }
        const marquee = press => {
            const start = pointAt(press), before = press.shiftKey ? [...picked] : []
            hold(press, now => {
                const area = {
                    x: Math.min(start.x, now.x), y: Math.min(start.y, now.y),
                    width: Math.abs(now.x - start.x), height: Math.abs(now.y - start.y),
                }
                const met = things().filter(each =>
                    (isBox(each) || each.classList.contains('drawn')) && meets(area, roundOf(each)))
                picked = new Set([...before, ...met.map(each => each.dataset.ref)])
                drawOver(markAt(area, 'area'))
            }, () => {}, () => pick(before))
        }
        // The line gets a new point when it went some way, so a slow hand draws no
        // more of them than a quick one. The service keeps 1,000.
        const ink = press => {
            let points = [pointAt(press)]
            const path = () => `M${points.map(({x, y}) => `${x} ${y}`).join('L')}`
            hold(press, now => {
                const last = points.at(-1)
                if (Math.hypot(now.x - last.x, now.y - last.y) * looks.scale < 3) return
                points.push(now)
                if (points.length >= 1000) points = points.filter((_, at) => at % 2 === 0 || at === points.length - 1)
                drawOver(make('path', {class: 'line', d: path()}))
            }, now => {
                const last = points.at(-1)
                if (now.x !== last.x || now.y !== last.y) points.push(now)
                const line = make('g', {class: 'drawn'})
                line.append(make('path', {d: path()}))
                // It stays until the app has drawn it.
                view().append(line)
                tell({do: 'draw', points: points.map(({x, y}) => [x, y])})
                lamplighter.comments?.letGo()
            })
        }

        // Typing.

        // The most words the service keeps on each kind of part.
        const longest = {box: 200, group: 60, arrow: 60}
        const kindOf = element =>
            Object.keys(longest).find(kind => element.classList.contains(kind))
        const onScreen = place => {
            const from = board().getBoundingClientRect()
            return new DOMRect(
                place.x * looks.scale + looks.x + from.left, place.y * looks.scale + looks.y + from.top,
                place.width * looks.scale, place.height * looks.scale)
        }
        // Where the words of a thing are on the screen, or would be.
        const wordsAt = element => {
            const kind = kindOf(element)
            if (kind === 'box') return onScreen(placeOf(element))
            const box = element.querySelector('rect')?.getBoundingClientRect()
            if (kind === 'group') {
                const name = element.querySelector('text').getBoundingClientRect()
                return new DOMRect(name.left, name.top, box.width - (name.left - box.left), name.height)
            }
            const line = element.querySelector('path')
            const half = line.getPointAtLength(line.getTotalLength() / 2)
                .matrixTransform(line.getScreenCTM())
            const middle = box ? {x: box.left + box.width / 2, y: box.top + box.height / 2} : half
            const width = Math.max(box?.width ?? 0, 150 * looks.scale)
            return new DOMRect(middle.x - width / 2, middle.y, width, 0)
        }
        const px = number => `${number}px`
        // Puts the field over the words. It grows both ways with them, so they stay
        // in the middle, as they are drawn.
        const lay = () => {
            const {field, element} = typed
            const at = wordsAt(element), {scale} = looks
            const own = getComputedStyle(element.querySelector('text') ?? element)
            Object.assign(field.style, {
                fontFamily: own.fontFamily, fontSize: px(parseFloat(own.fontSize) * scale),
                width: px(at.width), height: '0', padding: `0 ${px(kindOf(element) === 'group' ? 0 : 6 * scale)}`,
            })
            const needs = field.scrollHeight, height = Math.max(needs, at.height)
            Object.assign(field.style, {
                height: px(height), paddingTop: px((height - needs) / 2),
                left: px(at.left), top: px(at.top + at.height / 2 - height / 2),
            })
        }
        // Opens a field on a thing. `made` is what a new box is without its words.
        const type = (element, made = null) => {
            const kind = kindOf(element), field = document.createElement('textarea')
            const was = element.dataset.words ?? ''
            field.value = was
            field.maxLength = longest[kind]
            field.rows = 1
            // What macOS offers for a word would stay over the board after the field.
            field.spellcheck = false
            field.setAttribute('autocorrect', 'off')
            field.setAttribute('writingsuggestions', 'false')
            field.setAttribute('aria-label', element.getAttribute('aria-label') ?? (was || tool('empty').dataset.words))
            element.classList.add('typed')
            Object.assign(field.style, {
                position: 'absolute', boxSizing: 'border-box', margin: '0', border: '0',
                resize: 'none', overflow: 'hidden', lineHeight: '1.35', borderRadius: '4px',
                outline: '2px solid rgb(74 134 146)', outlineOffset: '1px',
                textAlign: kind === 'group' ? 'left' : 'center',
                color: getComputedStyle(element.querySelector('text') ?? element).fill,
                background: kind === 'box' ? 'transparent' : getComputedStyle(document.documentElement).backgroundColor,
            })
            typed = {field, element, ref: element.dataset.ref, was, made, draft: null}
            board().parentNode.append(field)
            pick([])
            lay()
            field.focus()
            field.select()
            // The first press chose the part to write about.
            lamplighter.comments?.letGo()
        }
        const sizes = {
            box: [146, 60], oval: [150, 74], diamond: [160, 96], note: [130, 110], text: [220, 36],
        }
        // The place of a new box round a point.
        const standard = (form, middle) => {
            const [width, height] = sizes[form]
            return {x: middle.x - width / 2, y: middle.y - height / 2, width, height}
        }
        // A new box with a field for its words. It is made once you are done there.
        const typeNew = (form, place, from = null) => {
            const {x, y, width, height} = place, middle = middleOf(place)
            const element = make('g', {
                class: `box ${form}${form === 'note' ? ' c-sand' : ''}`, 'data-place': `${x} ${y} ${width} ${height}`,
            })
            const shown = {
                oval: () => make('ellipse', {cx: middle.x, cy: middle.y, rx: width / 2, ry: height / 2}),
                diamond: () => make('path', {
                    d: `M${middle.x} ${y}L${x + width} ${middle.y}L${middle.x} ${y + height}L${x} ${middle.y}Z`,
                }),
            }[form]?.() ?? make('rect', {x, y, width, height, rx: 10})
            shown.classList.add('form')
            // It lends the field its typeface.
            element.append(shown, make('text', {}))
            view().append(element)
            type(element, {do: 'add', shape: form, place: [x, y, width, height], ...(from ? {from} : {})})
            // It stays also when the page closes before a word is typed.
            if (form !== 'text') keepDraft()
        }
        const wordsIn = field => field.value.trim().replace(/\s+/g, ' ')
        const saidOf = ({field, ref, was, made}) => {
            const text = wordsIn(field)
            // Of a text with no words there is nothing to see. Any other is drawn.
            if (made) return text || made.shape !== 'text' ? {...made, text} : {}
            return text === was ? {} : {do: 'typed', refs: [ref], was, text}
        }
        const finish = isKept => {
            const {field, draft} = typed, said = isKept ? saidOf(typed) : {}
            clearTimeout(draft)
            typed = waiting = null
            // The app answers with a drawing, and until then the words stay.
            field.readOnly = true
            field.blur()
            tell(said)
        }
        const keepDraft = () => {
            typed.draft = null
            tell({do: 'draft', draft: saidOf(typed)})
        }

        // Another drawing, in the place of the one that is there. The tools stay, and
        // so does what you look at.
        const put = text => {
            const drawn = new DOMParser().parseFromString(text, 'text/html')
            document.querySelector('style').replaceWith(drawn.querySelector('style'))
            const next = drawn.getElementById('view')
            if (!view() || !next) {
                document.querySelector('main').replaceWith(drawn.querySelector('main'))
                return begin()
            }
            for (const field of document.querySelectorAll('textarea')) field.remove()
            const had = new Map(boxes().map(each => [each.dataset.ref, each.dataset.place]))
            view().replaceWith(next)
            for (const name of ['undo', 'redo']) tool('foot').querySelector(`[data-do=${name}]`).disabled =
                drawn.querySelector(`#foot [data-do=${name}]`).disabled
            tool('empty').hidden = drawn.getElementById('empty').hidden
            const chosen = next.dataset.picked
            if (chosen) picked = new Set(chosen.split(' '))
            picked = new Set(things().map(each => each.dataset.ref).filter(ref => picked.has(ref)))
            wear()
            // What a chat added may stand where you don't look.
            const seen = board().getBoundingClientRect()
            const isHidden = boxes().some(each => {
                const at = onScreen(placeOf(each)), {ref} = each.dataset
                return !had.has(ref) && !picked.has(ref)
                    && (at.right < seen.left || at.bottom < seen.top || at.left > seen.right || at.top > seen.bottom)
            })
            // "Undo" of "Tidy up" spreads a board over more than you look at.
            const isCut = isGoneBack && boxes().some(each => {
                const at = onScreen(placeOf(each)), {ref, place} = each.dataset
                return had.get(ref) !== place
                    && (at.left < seen.left || at.top < seen.top || at.right > seen.right || at.bottom > seen.bottom)
            })
            if (isShownWhole || isHidden || isCut) showAll()
            isShownWhole = false
        }

        // What you do on the page.

        const press = event => {
            const {target} = event, single = pickedThings()[0]
            if (event.buttons & 4 || isSpaceDown) {
                let last = event
                return hold(event, (_, now) => {
                    pan(now.clientX - last.clientX, now.clientY - last.clientY)
                    last = now
                }, () => {})
            }
            if (inHand === 'pen') return ink(event)
            if (target.closest('[data-dot]')) return wire(event, single)
            if (target.closest('[data-size]')) return resize(event, single)
            const element = under(target)
            if (inHand === 'arrow') return isBox(element) ? wire(event, element) : marquee(event)
            if (inHand !== 'pick') return outline(event, inHand === 'shape' ? shape : inHand)
            if (event.detail === 2) {
                if (!element) return typeNew('box', standard('box', pointAt(event)))
                if (kindOf(element)) return type(element)
            }
            if (!element) return marquee(event)
            // The ground of a group is all that stands on it.
            const refs = element.classList.contains('group')
                ? boxes().filter(each => each.dataset.group === element.dataset.ref.slice(6)).map(each => each.dataset.ref)
                : [element.dataset.ref]
            const wasPicked = refs.every(ref => picked.has(ref))
            if (event.shiftKey) {
                const others = [...picked].filter(ref => !refs.includes(ref))
                return pick(wasPicked ? others : [...picked, ...refs])
            }
            if (!wasPicked) pick(refs)
            // One of several that is only pressed is then the one that is picked.
            move(event, [...picked], () => pick(refs))
        }
        let isSpaceDown = false

        const does = button => {
            const {tool: name, shape: form, zoom: way, color, do: deed} = button.dataset
            if (name) {
                // A second press on "Shape" offers its forms.
                const isAgain = name === 'shape' && inHand === 'shape' && tool('shapes').hidden
                take(name)
                if (isAgain) tool('shapes').hidden = false
            } else if (form) take('shape', form)
            else if (way) way === 'all' ? showAll() : zoom(way === 'in' ? 1.25 : 0.8)
            else if (color) tell({do: 'color', refs: [...picked], color})
            else if (['tidy', 'undo', 'redo'].includes(deed)) {
                if (deed === 'tidy') isShownWhole = true
                tell({do: deed})
            } else tell({do: deed, refs: [...picked]})
        }

        addEventListener('mousedown', event => {
            if (!event.isTrusted || event.button > 1 || hand || !view()) return
            if (typed) {
                if (event.target === typed.field) return
                finish(true)
                // The field and a new box stay until the app has drawn them.
            }
            if (event.target.closest('.tools')) {
                // The keyboard stays with the board.
                return event.preventDefault()
            }
            tool('shapes').hidden = true
            // Or the words the mouse passes would be selected.
            event.preventDefault()
            window.focus()
            press(event)
        }, true)
        addEventListener('click', event => {
            const button = event.isTrusted && event.target.closest?.('.tools button')
            if (button) does(button)
        }, true)
        addEventListener('mousemove', event => {
            if (!event.isTrusted || !hand) return
            // The button was let go where the page couldn't see it. `which` is the
            // button this event itself tells of. `buttons` is what the mouse holds by
            // now, which may be later than the event.
            if (event.which) hand.move(event); else hand.end(event)
        }, true)
        addEventListener('mouseup', event => {
            if (event.isTrusted && hand) hand.end(event)
        }, true)
        addEventListener('wheel', event => {
            if (!event.isTrusted || !view()) return
            event.preventDefault()
            if (event.ctrlKey || event.metaKey) zoom(Math.exp(-event.deltaY / 200), event)
            else pan(-event.deltaX, -event.deltaY)
        }, {capture: true, passive: false})
        // Two fingers on the trackpad. Each of these events says how large it is by
        // now, from where it began.
        let pinched = 1
        addEventListener('gesturestart', event => {
            if (!view()) return
            event.preventDefault()
            pinched = 1
        }, true)
        addEventListener('gesturechange', event => {
            if (!event.isTrusted || !view()) return
            event.preventDefault()
            zoom(event.scale / pinched, event)
            pinched = event.scale
        }, true)

        const tools = {v: 'pick', n: 'note', s: 'shape', l: 'arrow', t: 'text', p: 'pen'}
        addEventListener('keydown', event => {
            // A key that ends a letter being put together is for that letter.
            if (!event.isTrusted || !view() || event.isComposing || event.keyCode === 229) return
            if (typed) {
                if (event.key !== 'Enter' && event.key !== 'Escape') return
                event.preventDefault()
                return finish(event.key === 'Enter')
            }
            const key = event.key.toLowerCase(), isCommand = event.metaKey || event.ctrlKey
            const done = isCommand
                ? {z: () => tell({do: event.shiftKey ? 'redo' : 'undo'}),
                    d: () => { if (picked.size) tell({do: 'copy', refs: [...picked]}) },
                    c: () => { if (picked.size) tell({do: 'hold', refs: [...picked]}) },
                    v: () => tell({do: 'paste'}),
                    a: () => pick(things().filter(each => roundable(each)).map(each => each.dataset.ref)),
                }[key]
                : {
                    escape: () => hand ? hand.callOff() : inHand === 'pick' ? pick([]) : take('pick'),
                    delete: () => { if (picked.size) tell({do: 'remove', refs: [...picked]}) },
                    ' ': () => { isSpaceDown = true },
                    ...Object.fromEntries(Object.entries(tools).map(([letter, name]) => [letter, () => take(name)])),
                }[key === 'backspace' ? 'delete' : key]
            if (!done || event.altKey) return
            event.preventDefault()
            done()
        }, true)
        const roundable = element => isBox(element) || element.classList.contains('drawn')
        addEventListener('keyup', event => { if (event.key === ' ') isSpaceDown = false }, true)
        addEventListener('input', event => {
            if (!event.isTrusted || event.target !== typed?.field) return
            lay()
            // Not put off by the next key, so what is kept is never old.
            typed.draft ??= setTimeout(keepDraft, 200)
        }, true)
        // The keyboard went to something else, such as another app. An empty field is
        // then one you weren't done with, and it takes no box out. A new box stays.
        const keyboardLeft = () => {
            isSpaceDown = false
            if (typed) finish(typed.made !== null || wordsIn(typed.field) !== '')
        }
        addEventListener('blur', event => {
            if (event.target === typed?.field) keyboardLeft()
        }, true)

        // The page opens before it has a size, and all of the board is shown once it
        // has one.
        const begin = () => {
            if (!view()) return
            board().append(over)
            looks = {x: 0, y: 0, scale: 1}
            showAll()
            new ResizeObserver(() => { isAllShown ? showAll() : wear() }).observe(board())
        }
        document.readyState === 'loading' ? addEventListener('DOMContentLoaded', begin) : begin()

        return {
            keyboardLeft,
            // Puts another drawing in place. The text is the app's own, with every
            // word of the board escaped, as the page's first text was.
            draw: text => {
                if (hand || typed) waiting = text; else put(text)
            },
            // For the comments: shows a part, and tells when what you look at moves.
            reveal: part => {
                const element = view() && things().find(each => each.dataset.part === part)
                if (!element) return
                const seen = board().getBoundingClientRect(), at = element.getBoundingClientRect()
                if (at.left > 0 && at.top > 0 && at.right < seen.width && at.bottom < seen.height) return
                pan(seen.width / 2 - at.left - at.width / 2, seen.height / 2 - at.top - at.height / 2)
            },
            follow: run => { follower = run },
        }
        """#
}
