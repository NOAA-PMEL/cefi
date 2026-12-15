import dash_design_kit as ddk
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots
from dash import Dash, Input, Output, callback, dcc, no_update

app = Dash(__name__)
server = app.server

variables = {
    "Air_Temp": "http://auk.pmel.noaa.gov:8080/erddap/tabledap/TELOST01_ATRH_12345",
    "RH": "http://auk.pmel.noaa.gov:8080/erddap/tabledap/TELOST01_ATRH_12345",
    "BaroPres ": "http://auk.pmel.noaa.gov:8080/erddap/tabledap/TELOST01_baro_10943195",
    # http://auk.pmel.noaa.gov:8080/erddap/tabledap/TELOST01_ST01
    "DownwellingLongWaveRad ": "http://auk.pmel.noaa.gov:8080/erddap/tabledap/TELOST01_LWR_240694",
    "CaseTemp": "http://auk.pmel.noaa.gov:8080/erddap/tabledap/TELOST01_LWR_240694",
    "Temperature": "http://auk.pmel.noaa.gov:8080/erddap/tabledap/TELOST01_SSC_12345",
    "Conductivity": "http://auk.pmel.noaa.gov:8080/erddap/tabledap/TELOST01_SSC_12345",
    "Pressure": "http://auk.pmel.noaa.gov:8080/erddap/tabledap/TELOST01_SSC_12345",
    "ShortWaveRad": "http://auk.pmel.noaa.gov:8080/erddap/tabledap/TELOST01_SWR_247283",
    "U_wind": "http://auk.pmel.noaa.gov:8080/erddap/tabledap/TELOST01_WIND_99999",
    "V_wind": "http://auk.pmel.noaa.gov:8080/erddap/tabledap/TELOST01_WIND_99999",
    "Wind_Speed": "http://auk.pmel.noaa.gov:8080/erddap/tabledap/TELOST01_WIND_99999",
    "Gust": "http://auk.pmel.noaa.gov:8080/erddap/tabledap/TELOST01_WIND_99999",
    "Compass": "http://auk.pmel.noaa.gov:8080/erddap/tabledap/TELOST01_WIND_99999",
}


app.layout = ddk.App(
    [
        ddk.Header(
            [
                ddk.Logo(src=app.get_asset_url("logo.png")),
                ddk.Title("Engineering Data"),
            ]
        ),
        ddk.ControlCard(children=[
            ddk.CardHeader(title="Variable"),
            ddk.ControlItem(children=[
                dcc.Dropdown(id='variable', multi=True, options=[
                    {"value": "Air_Temp", "label": "Air Temperature"},
                    {"value": "RH", "label": "Relative Humidity"},
                    {"value": "BaroPres", "label": "Barometric Pressure"},
                    {"value": "DownwellingLongWaveRad", "label": "Downwelling Longwave Radiation"},
                    {"value": "CaseTemp", "label": "Case Temperature"},
                    {"value": "Temperature", "label": "Temperature"},
                    # "Conductivity",
                    # "Pressure",
                    # "ShortWaveRad",
                    # "U_wind",
                    # "V_wind",
                    # "Wind_Speed",
                    # "Gust",
                    # "Compass",
                ])
            ])
        ]),
        ddk.Card(
            children=ddk.Graph(id="graph"),
        ),
    ],
    show_editor=True,
)

@app.callback(
    [
        Output("graph", "figure")
    ],
    [
        Input("variable", "value")
    ]
)
def make_plot(in_variable):
    if not in_variable:
        return no_update
    fig = make_subplots(cols = 1, rows=len(in_variable))
    for idx, var in enumerate(in_variable):
        url = f'{variables[var]}.csv? + quote(time, {var}&time>=2026-07-04T00:00%3A00Z &time%3C=2026-07-06T09%3A00%3A00Z&orderBy(%22time%22)'
        print(url)
        df = pd.read_csv(url, skiprows=[1])
        plot = px.line(df, x='time', y=var)
        fig.add_trace(plot, col=1, row=idx)
    return fig

if __name__ == "__main__":
    app.run(debug=True,port = 8050)

