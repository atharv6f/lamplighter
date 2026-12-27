"""A chart in a PowerPoint file, with its numbers in it to change."""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false

import re
from typing import Any

from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_TICK_LABEL_POSITION

from lamplighter.adapters.powerpoint.words import clean, color, points, units
from lamplighter.ports import ChartSpot

# The numbers go into a small Excel file inside the chart. The library that
# writes it takes a text that starts like one of these for a formula or a
# link. A name can come from a website, so it must stay a name.
_NOT_A_NAME = re.compile(r"\{?=|[a-z]+:", re.I)


def add_chart(shapes: Any, chart: ChartSpot) -> None:
    """Put a chart on a slide. One without numbers isn't drawn."""
    if not chart.values:
        return
    data = CategoryChartData(number_format="General")
    data.categories = [_as_name(name) for name in chart.names]
    data.add_series("Value", chart.values)
    line = chart.kind == "line"
    spot = chart.spot
    kind = XL_CHART_TYPE.LINE_MARKERS if line else XL_CHART_TYPE.COLUMN_CLUSTERED
    place = (spot.x, spot.y, spot.width, spot.height)
    made = shapes.add_chart(kind, *(units(each) for each in place), data).chart
    made.has_legend = made.has_title = False
    made.font.name = clean(chart.label_font) or None
    made.font.size = points(chart.label_size)
    made.font.color.rgb = color(chart.label_color)
    made.value_axis.visible = False
    made.value_axis.has_major_gridlines = False
    if min(chart.values) >= 0:
        # Bars that start above zero would make a small difference look large.
        made.value_axis.minimum_scale = 0
    names = made.category_axis
    names.format.line.fill.background()
    names.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    _paint(made.plots[0], chart)


def _paint(plot: Any, chart: ChartSpot) -> None:
    line = chart.kind == "line"
    plot.has_data_labels = True
    labels = plot.data_labels
    labels.number_format = "#,##0.###" if _has_fractions(chart) else "#,##0"
    labels.number_format_is_linked = False
    labels.position = XL_LABEL_POSITION.ABOVE if line else XL_LABEL_POSITION.OUTSIDE_END
    series, paint = plot.series[0], color(chart.color)
    if line:
        series.smooth = False
        series.format.line.color.rgb = paint
        series.format.line.width = units(6)
        series.marker.format.fill.solid()
        series.marker.format.fill.fore_color.rgb = paint
        series.marker.format.line.color.rgb = paint
    else:
        plot.gap_width = 67
        series.invert_if_negative = False
        series.format.fill.solid()
        series.format.fill.fore_color.rgb = paint


def _has_fractions(chart: ChartSpot) -> bool:
    return any(value != int(value) for value in chart.values)


def _as_name(name: str) -> str:
    text = clean(name)
    return f" {text}" if _NOT_A_NAME.match(text) else text
