import dash
from dash import dcc, html, Input, Output
import plotly.graph_objects as go
import numpy as np

def stationary_distribution(s, p_LY, p_Y, p_notL_notY):

    p_notLY = 1.0 - p_LY
    p_notY  = 1.0 - p_Y

    T = p_LY * p_Y + p_notL_notY * p_notY

    w1 = (p_Y ** 4) * (p_notLY ** 7) * (s ** 0) * (T ** 0)
    w2 = (p_Y ** 3) * (p_notLY ** 6) * (s ** 1) * (T ** 1)
    w3 = (p_Y ** 2) * (p_notLY ** 5) * (s ** 2) * (T ** 2)
    w4 = (p_Y ** 1) * (p_notLY ** 4) * (s ** 3) * (T ** 3)
    w5 = (p_Y ** 0) * (p_notLY ** 3) * (s ** 4) * (T ** 4)
    w6 = (p_Y ** 0) * (p_notLY ** 2) * (s ** 5) * (T ** 4)
    w7 = (p_Y ** 0) * (p_notLY ** 1) * (s ** 6) * (T ** 4)
    w8 = (p_Y ** 0) * (p_notLY ** 0) * (s ** 7) * (T ** 4)

    weights = np.array([w1, w2, w3, w4, w5, w6, w7, w8], dtype=float)

    # avoid division by zero

    total = weights.sum()
    if total == 0.0:
        return np.zeros_like(weights)

    pi = weights / total
    return pi

app = dash.Dash(__name__)
server = app.server

app.layout = html.Div(
    style={"fontFamily": "Arial", "margin": "20px auto", "maxWidth": "1000px", "padding": "10px"},
    children=[
        html.H1(
            "Literal Automaton – Stationary Distribution",
            style={"textAlign": "center", "marginBottom": "8px"}
        ),

        html.Div(
            style={"display": "flex", "flexDirection": "column", "gap": "24px", "alignItems": "stretch"},
            children=[
                html.Div(
                    style={"flex": "1", "minHeight": "38vh", "height": "55vh", "width": "100%"},
                    children=[
                        dcc.Graph(id="stationary-bar", style={"height": "100%", "width": "100%"}),
                    ],
                ),
                html.Div(
                    style={"flex": "0", "padding": "6px 8px", "display": "flex", "flexDirection": "column", "gap": "12px", "width": "100%"},
                    children=[
                        html.Div(children=[html.Label("Sensitivity s"),
                            dcc.Slider(
                                id="s-slider",
                                min=1.0,
                                max=25.0,
                                step=0.1,
                                value=10.0,
                                marks={i: str(i) for i in range(1, 26, 4)},
                            )
                        ]),

                        html.Div(children=[html.Label("P(L | Y)"),
                            dcc.Slider(
                                id="pLY-slider",
                                min=0.0,
                                max=1.0,
                                step=0.01,
                                value=0.5,
                                marks={0.0: "0.0", 0.5: "0.5", 1.0: "1.0"},
                            )
                        ]),

                        html.Div(children=[html.Label("P(Y)"),
                            dcc.Slider(
                                id="pY-slider",
                                min=0.0,
                                max=1.0,
                                step=0.01,
                                value=0.5,
                                marks={0.0: "0.0", 0.5: "0.5", 1.0: "1.0"},
                            )
                        ]),

                        html.Div(children=[html.Label("P(¬L | ¬Y)"),
                            dcc.Slider(
                                id="pNotLNotY-slider",
                                min=0.0,
                                max=1.0,
                                step=0.01,
                                value=0.5,
                                marks={0.0: "0.0", 0.5: "0.5", 1.0: "1.0"},
                            )
                        ]),
                    ],
                ),
            ],
        ),
    ],
)


@app.callback(
    Output("stationary-bar", "figure"),
    Input("s-slider", "value"),
    Input("pLY-slider", "value"),
    Input("pY-slider", "value"),
    Input("pNotLNotY-slider", "value"),
)
def update_bar(s, p_LY, p_Y, p_notL_notY):
    pis = stationary_distribution(s, p_LY, p_Y, p_notL_notY)

    x_states = list(range(1, 9))

    fig = go.Figure()

    fig.add_bar(
        x=x_states,
        y=pis,
        width=0.8,
        name="Stationary probability",
    )

    fig.add_shape(
        type="line",
        x0=4.5,
        x1=4.5,
        y0=0,
        y1=max(1.0, float(pis.max()) * 1.05 if pis.max() > 0 else 1.0),
        line=dict(dash="dash"),
    )

    fig.update_layout(
        xaxis_title="State",
        yaxis_title="π (stationary probability)",
        xaxis=dict(tickmode="linear", dtick=1),
        yaxis=dict(range=[0, 1]),
        bargap=0.1,
        showlegend=False,
        margin=dict(l=40, r=20, t=30, b=40),
    )

    fig.add_annotation(
        x=2.25,
        y=1.02,
        xref="x",
        yref="paper",
        text="Forgotten",
        showarrow=False,
    )
    fig.add_annotation(
        x=6.5,
        y=1.02,
        xref="x",
        yref="paper",
        text="Memorized",
        showarrow=False,
    )

    return fig

if __name__ == "__main__":
    app.run(debug=True)