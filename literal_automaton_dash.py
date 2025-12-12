import dash
from dash import dcc, html
from dash.dependencies import Input, Output, State
import plotly.graph_objects as go
import random
import math
import time
import os

# --- Constants ---
WIDTH, HEIGHT = 1200, 700
PIXELS_PER_M = 2.5
LANE_WIDTH = 5      # Meters
INITIAL_LANE_COUNTS = {
    "north": 3,
    "east": 2,
    "south": 3,
    "west": 3,
}

# City Block Dimensions
BLOCK_WIDTH_M = 200.0  
BLOCK_HEIGHT_M = 150.0
CORNER_RADIUS = 30.0   

FPS = 30 # Reduced for web
DT = 1.0 / FPS
MAX_SPEED = 30.0       # ~108 km/h
CORNER_SPEED_LIMIT = 15.0
ACCEL = 2.0
BRAKING = 3.0
SAFE_GAP = 1.5         # Seconds
MERGE_ZONE_M = 50.0    # Distance to merge before lane ends

# Demand / Arrival Tuning
BASE_DEMAND = 0.2
BASE_ARRIVAL_RATE = 0.2
MAX_ARRIVAL_RATE = 3.5
DEMAND_RISE_RATE = 0.1
DEMAND_FALL_RATE = 0.05
SURGE_ON_WIDEN = 0.0
SURGE_DECAY = 0.25
THROUGHPUT_WINDOW = 60.0
CAR_CAP = 200 # Reduced for web performance

# Traffic Lights
TRAFFIC_LIGHT_CYCLE = 40.0

# Bottleneck Configuration
BOTTLENECK_SIDE = "east"
BOTTLENECK_MAX_LANES = 2

# Travel-time-driven demand perception
TAU_DEMAND = 5.0
DEMAND_ELASTICITY = 2.5

# MOBIL Lane Change Parameters
MOBIL_POLITENESS = 0.3
MOBIL_THRESHOLD = 0.1
MOBIL_MAX_BRAKE = -4.0
MOBIL_RIGHT_BIAS = 0.1

# --- Helper Functions ---
def lerp_color(c1, c2, t):
    t = max(0.0, min(1.0, t))
    return "rgb({},{},{})".format(
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )

def speed_to_color(ratio):
    ratio = max(0.0, min(1.0, ratio))
    if ratio < 0.5:
        return lerp_color((231, 76, 60), (241, 196, 15), ratio / 0.5)
    return lerp_color((241, 196, 15), (46, 204, 113), (ratio - 0.5) / 0.5)

def idm_acc(my_speed, gap, lead_speed, desired_speed, in_corner):
    limit = CORNER_SPEED_LIMIT if in_corner else desired_speed
    s_star = 2.0 + (my_speed * SAFE_GAP) + \
             (my_speed * (my_speed - lead_speed)) / (2 * math.sqrt(ACCEL * BRAKING))
    acc = ACCEL * (1 - (my_speed / max(0.1, limit))**4 - (s_star / max(0.1, gap))**2)
    return acc

# --- Classes ---
class TrafficLight:
    def __init__(self, position, label, offset=0.0):
        self.position = position
        self.label = label
        self.offset = offset
        self.state = "green"
        
    def update(self, sim_time):
        cycle_pos = ((sim_time + self.offset) % TRAFFIC_LIGHT_CYCLE) / TRAFFIC_LIGHT_CYCLE
        if cycle_pos < 0.8:
            self.state = "green"
        elif cycle_pos < 0.9:
            self.state = "yellow"
        else:
            self.state = "red"

class RoundRectTrack:
    def __init__(self, lane_counts):
        self.str_w = BLOCK_WIDTH_M
        self.str_h = BLOCK_HEIGHT_M
        self.arc_len = (math.pi * CORNER_RADIUS) / 2
        self.exit_len = 100.0
        self.set_lane_counts(lane_counts)
        
        self.total_len = (2 * self.str_w) + (2 * self.str_h) + (3 * self.arc_len) + self.exit_len
        
        self.off_x = (WIDTH - (self.str_w + 2*CORNER_RADIUS) * PIXELS_PER_M) / 2 + (CORNER_RADIUS * PIXELS_PER_M)
        self.off_y = (HEIGHT - (self.str_h + 2*CORNER_RADIUS) * PIXELS_PER_M) / 2 + (CORNER_RADIUS * PIXELS_PER_M)

    def set_lane_counts(self, lane_counts):
        self.lane_counts = dict(lane_counts)
        self.max_lanes = max(self.lane_counts.values())

    def max_lane_count(self):
        return self.max_lanes

    def segment_at(self, dist):
        d = dist
        steps = [
            ("north", self.str_w),
            ("ne", self.arc_len),
            ("east", self.str_h),
            ("se", self.arc_len),
            ("south", self.str_w),
            ("sw", self.arc_len),
            ("west", self.str_h),
            ("exit", self.exit_len),
        ]
        for name, length in steps:
            if d < length:
                return name, d, length
            d -= length
        return "exit", 0, self.exit_len

    def lane_count_at(self, dist):
        section, section_dist, section_len = self.segment_at(dist)
        
        straight_next = {
            "north": "east",
            "east": "south",
            "south": "west",
            "west": "exit",
            "exit": "exit"
        }
        
        corner_next = {
            "ne": "east",
            "se": "south",
            "sw": "west",
        }

        if section in straight_next:
            current_count = self.lane_counts.get(section, self.lane_counts.get("west", 3))
            next_count = self.lane_counts.get(straight_next[section], self.lane_counts.get("west", 3))
            
            dist_to_end = section_len - section_dist
            if dist_to_end < MERGE_ZONE_M:
                t = (MERGE_ZONE_M - dist_to_end) / MERGE_ZONE_M
                return current_count + (next_count - current_count) * t
            else:
                return float(current_count)
                
        elif section in corner_next:
            return float(self.lane_counts[corner_next[section]])
            
        return float(self.lane_counts.get("west", 3))

    def available_lanes(self, dist):
        return max(1, int(math.floor(self.lane_count_at(dist) + 1e-6)))

    def get_pos_and_angle(self, dist, lateral_offset):
        # Top Straight
        if dist < self.str_w:
            x = dist
            y = -CORNER_RADIUS - lateral_offset
            return self.screen(x, y), 0
        dist -= self.str_w
        
        # Top-Right Arc
        if dist < self.arc_len:
            ang = -math.pi/2 + (dist/self.arc_len)*(math.pi/2)
            r = CORNER_RADIUS + lateral_offset
            x = self.str_w + r * math.cos(ang)
            y = r * math.sin(ang)
            return self.screen(x, y), ang + math.pi/2
        dist -= self.arc_len
        
        # Right Straight
        if dist < self.str_h:
            x = self.str_w + CORNER_RADIUS + lateral_offset
            y = dist
            return self.screen(x, y), math.pi/2
        dist -= self.str_h
        
        # Bottom-Right Arc
        if dist < self.arc_len:
            ang = 0 + (dist/self.arc_len)*(math.pi/2)
            r = CORNER_RADIUS + lateral_offset
            x = self.str_w + r * math.cos(ang)
            y = self.str_h + r * math.sin(ang)
            return self.screen(x, y), ang + math.pi/2
        dist -= self.arc_len
        
        # Bottom Straight
        if dist < self.str_w:
            x = self.str_w - dist
            y = self.str_h + CORNER_RADIUS + lateral_offset
            return self.screen(x, y), math.pi
        dist -= self.str_w
        
        # Bottom-Left Arc
        if dist < self.arc_len:
            ang = math.pi/2 + (dist/self.arc_len)*(math.pi/2)
            r = CORNER_RADIUS + lateral_offset
            x = r * math.cos(ang)
            y = self.str_h + r * math.sin(ang)
            return self.screen(x, y), ang + math.pi/2
        dist -= self.arc_len
        
        # Left Straight
        if dist < self.str_h:
            x = -CORNER_RADIUS - lateral_offset
            y = self.str_h - dist
            return self.screen(x, y), -math.pi/2
        dist -= self.str_h
        
        # Exit Straight
        x = -CORNER_RADIUS - lateral_offset
        y = -dist
        return self.screen(x, y), -math.pi/2
            
        return (0,0), 0

    def screen(self, x, y):
        return (self.off_x + x * PIXELS_PER_M, self.off_y + y * PIXELS_PER_M)
    
    def is_in_corner(self, dist):
        d = dist
        steps = [self.str_w, self.arc_len, self.str_h, self.arc_len, self.str_w, self.arc_len, self.str_h, self.exit_len]
        curr = 0
        for i, length in enumerate(steps):
            if d < curr + length:
                return (i % 2 == 1)
            curr += length
        return False

class Car:
    def __init__(self, id, track):
        self.id = id
        self.track = track
        self.dist = 0
        self.speed = 0
        self.length = 5.0
        self.last_lap_time = 0.0
        self.last_lane_change = -999.0
        
        self.target_lane = 0
        self.current_lane = 0.0
        
        self.desired_speed = random.gauss(MAX_SPEED, 2.0)
        self.color = random.choice(["#e74c3c", "#3498db", "#f1c40f", "#8e44ad", "#2ecc71"])

    def update(self, dt, lead_dist, lead_speed):
        # Smooth Lane Drift
        diff = self.target_lane - self.current_lane
        if abs(diff) > 0.01:
            self.current_lane += diff * 2.0 * dt
        else:
            self.current_lane = self.target_lane
            
        # Physics (IDM)
        limit = CORNER_SPEED_LIMIT if self.track.is_in_corner(self.dist + 10) else self.desired_speed
        
        s_star = 2.0 + (self.speed * SAFE_GAP) + \
                 (self.speed * (self.speed - lead_speed)) / (2 * math.sqrt(ACCEL * BRAKING))
        
        acc = ACCEL * (1 - (self.speed / limit)**4 - (s_star / max(0.1, lead_dist))**2)
        
        self.speed += acc * dt
        self.speed = max(0.0, self.speed)
        
        # Curvature correction
        scale = 1.0
        if self.track.is_in_corner(self.dist):
            lat_off = -(self.current_lane * LANE_WIDTH) - (LANE_WIDTH/2)
            r_car = max(1.0, CORNER_RADIUS + lat_off)
            scale = CORNER_RADIUS / r_car
            
        self.dist += self.speed * dt * scale
        
        if self.dist > self.track.total_len:
            self.finished = True

class Simulation:
    def __init__(self):
        self.lane_counts = dict(INITIAL_LANE_COUNTS)
        self.enforce_bottleneck_cap()
        self.track = RoundRectTrack(self.lane_counts)
        self.cars = []
        self.sim_time = 0.0
        self.demand_base = BASE_DEMAND
        self.demand_surge = 0.0
        self.spawn_accum = 0.0
        self.lap_events = []
        self.travel_times = []
        
        self.traffic_lights = []
        self.init_traffic_lights()
        
        self.history_max_len = 300
        self.history = []
        self.graph_update_timer = 0

        for _ in range(10): self.spawn_car()
            
        self.avg_speed = 0
        self.demand = 0.5
        self.demand_mult = 1.0

    def init_traffic_lights(self):
        pos1 = self.track.str_w
        pos2 = self.track.str_w + self.track.arc_len + self.track.str_h
        pos3 = pos2 + self.track.arc_len + self.track.str_w
        pos4 = pos3 + self.track.arc_len + self.track.str_h
        
        self.traffic_lights = [
            TrafficLight(pos1, "N", offset=0.0),
            TrafficLight(pos2, "E", offset=5.0),
            TrafficLight(pos3, "S", offset=10.0),
            TrafficLight(pos4, "W", offset=15.0)
        ]

    def enforce_bottleneck_cap(self):
        if BOTTLENECK_SIDE in self.lane_counts:
            capped = min(max(1, self.lane_counts[BOTTLENECK_SIDE]), BOTTLENECK_MAX_LANES)
            self.lane_counts[BOTTLENECK_SIDE] = capped

    def adjust_lanes(self, direction, delta):
        new_count = max(1, self.lane_counts[direction] + delta)
        if direction == BOTTLENECK_SIDE:
            new_count = min(new_count, BOTTLENECK_MAX_LANES)
        self.lane_counts[direction] = new_count
        self.enforce_bottleneck_cap()
        self.track.set_lane_counts(self.lane_counts)
        self.trigger_induced_demand()

    def widen_all(self):
        for direction in self.lane_counts.keys():
            if direction == BOTTLENECK_SIDE:
                continue
            self.lane_counts[direction] = self.lane_counts[direction] + 1
        self.enforce_bottleneck_cap()
        self.track.set_lane_counts(self.lane_counts)
        self.trigger_induced_demand()

    def trigger_induced_demand(self):
        self.demand_surge = min(1.0, self.demand_surge + SURGE_ON_WIDEN)

    def spawn_car(self):
        c = Car(len(self.cars), self.track)
        c.dist = 0.0
        c.speed = MAX_SPEED * 0.5
        c.last_lap_time = self.sim_time
        lanes_here = self.track.available_lanes(c.dist)
        c.target_lane = random.randint(0, lanes_here-1)
        c.current_lane = float(c.target_lane)
        
        safe = True
        for other in self.cars:
            if abs(other.dist - c.dist) < 15 and other.target_lane == c.target_lane:
                safe = False
        if safe:
            self.cars.append(c)

    def lane_context(self, subject, lane):
        leader, follower = None, None
        lead_gap, foll_gap = 999.0, 999.0
        for other in self.cars:
            if other == subject:
                continue
            if round(other.target_lane) != lane:
                continue
            d = other.dist - subject.dist
            if d > 0 and d < lead_gap:
                leader = other
                lead_gap = max(0.1, d - subject.length)
            elif d < 0 and abs(d) < foll_gap:
                follower = other
                foll_gap = max(0.1, abs(d) - other.length)
        return {
            "leader": leader,
            "leader_gap": lead_gap,
            "follower": follower,
            "follower_gap": foll_gap
        }

    def mobil_incentive(self, subject, curr_ctx, new_ctx):
        in_corner = self.track.is_in_corner(subject.dist)
        curr_acc = idm_acc(subject.speed, curr_ctx["leader_gap"], curr_ctx["leader"].speed if curr_ctx["leader"] else MAX_SPEED, subject.desired_speed, in_corner)
        new_acc = idm_acc(subject.speed, new_ctx["leader_gap"], new_ctx["leader"].speed if new_ctx["leader"] else MAX_SPEED, subject.desired_speed, in_corner)

        if new_acc < MOBIL_MAX_BRAKE:
            return 0.0, False

        delta_follow_curr = 0.0
        if curr_ctx["follower"]:
            foll = curr_ctx["follower"]
            foll_in_corner = self.track.is_in_corner(foll.dist)
            old_leader_speed = curr_ctx["leader"].speed if curr_ctx["leader"] else MAX_SPEED
            acc_old = idm_acc(foll.speed, curr_ctx["follower_gap"], old_leader_speed, foll.desired_speed, foll_in_corner)
            acc_new = idm_acc(foll.speed, curr_ctx["follower_gap"] + curr_ctx["leader_gap"] + subject.length, old_leader_speed, foll.desired_speed, foll_in_corner)
            delta_follow_curr = acc_new - acc_old

        delta_follow_new = 0.0
        follower_brake_ok = True
        if new_ctx["follower"]:
            foll = new_ctx["follower"]
            foll_in_corner = self.track.is_in_corner(foll.dist)
            old_leader_speed = new_ctx["leader"].speed if new_ctx["leader"] else MAX_SPEED
            acc_old = idm_acc(foll.speed, new_ctx["follower_gap"], old_leader_speed, foll.desired_speed, foll_in_corner)
            acc_new = idm_acc(foll.speed, max(0.1, new_ctx["follower_gap"] - subject.length), subject.speed, foll.desired_speed, foll_in_corner)
            delta_follow_new = acc_new - acc_old
            follower_brake_ok = acc_new > MOBIL_MAX_BRAKE

        incentive = (new_acc - curr_acc) + MOBIL_POLITENESS * (delta_follow_curr + delta_follow_new)
        return incentive, follower_brake_ok

    def plan_lane_mobil(self, car):
        avail = self.track.available_lanes(car.dist)
        car_lane = int(round(car.target_lane))

        lookahead = 120.0
        future_lanes = self.track.available_lanes(car.dist + lookahead)
        lane_ending = (car_lane >= future_lanes)

        best_lane = car_lane
        best_incentive = MOBIL_THRESHOLD
        
        if lane_ending:
            best_incentive = -9999.0

        curr_ctx = self.lane_context(car, car_lane)

        if not lane_ending and (self.sim_time - car.last_lane_change < 2.0):
            car.target_lane = car_lane
            return

        for cand in [car_lane - 1, car_lane + 1]:
            if cand < 0 or cand >= avail:
                continue
            
            if cand >= future_lanes:
                continue

            new_ctx = self.lane_context(car, cand)
            incentive, safety_ok = self.mobil_incentive(car, curr_ctx, new_ctx)
            
            if cand > car_lane:
                incentive += MOBIL_RIGHT_BIAS
            elif cand < car_lane:
                incentive -= MOBIL_RIGHT_BIAS
            
            if lane_ending:
                incentive += 50.0

            if safety_ok and incentive > best_incentive:
                best_incentive = incentive
                best_lane = cand

        if best_lane != car_lane:
            car.last_lane_change = self.sim_time
        car.target_lane = best_lane

    def update_demand_logic(self):
        # Induced Demand Model
        initial_lanes = sum(INITIAL_LANE_COUNTS.values())
        current_lanes = sum(self.lane_counts.values())
        
        expansion_ratio = current_lanes / max(1, initial_lanes)
        
        baseline_demand_val = 0.25
        target_demand = baseline_demand_val * (expansion_ratio ** 2.5) 
        
        rise_speed = 0.05 
        fall_speed = 0.1
        
        if self.demand_base < target_demand:
            self.demand_base += rise_speed * DT
        elif self.demand_base > target_demand:
            self.demand_base -= fall_speed * DT
            
        self.demand_base = max(0.0, min(1.0, self.demand_base))

    def step(self):
        self.sim_time += DT

        if self.cars:
            total_speed = sum(c.speed for c in self.cars)
            self.avg_speed = total_speed / len(self.cars)
        else:
            self.avg_speed = MAX_SPEED
        
        self.update_demand_logic()
        self.demand_surge = max(0.0, self.demand_surge - SURGE_DECAY * DT)
        self.demand = max(0.0, min(1.0, self.demand_base + self.demand_surge))

        self.cars = [c for c in self.cars if not getattr(c, 'finished', False)]

        arrival_rate = (BASE_ARRIVAL_RATE + (self.demand * MAX_ARRIVAL_RATE)) * self.demand_mult
        self.spawn_accum += arrival_rate * DT
        while self.spawn_accum >= 1.0 and len(self.cars) < CAR_CAP:
            self.spawn_car()
            self.spawn_accum -= 1.0

        for tl in self.traffic_lights:
            tl.update(self.sim_time)

        self.cars.sort(key=lambda x: x.dist, reverse=True)
        for c in self.cars:
            avail = self.track.available_lanes(c.dist)
            c.target_lane = min(max(0, c.target_lane), avail - 1)
            self.plan_lane_mobil(c)

            lead_d = 999
            lead_v = MAX_SPEED
            
            for other in self.cars:
                if other == c: continue
                if other.target_lane == c.target_lane:
                    d = other.dist - c.dist
                    if d > 0 and d < lead_d:
                        lead_d = d - c.length
                        lead_v = other.speed
            
            for tl in self.traffic_lights:
                if tl.state in ["red", "yellow"]:
                    dist_to_light = tl.position - c.dist
                    
                    if dist_to_light > 0 and dist_to_light < 150:
                        stop_dist = dist_to_light - 5.0
                        if stop_dist < lead_d:
                            lead_d = stop_dist
                            lead_v = 0.0

            c.update(DT, lead_d, lead_v)
            if getattr(c, 'finished', False):
                travel_time = self.sim_time - c.last_lap_time
                self.lap_events.append(self.sim_time)
                self.travel_times.append(travel_time)
                if len(self.travel_times) > 200:
                    self.travel_times.pop(0)

# --- Global Simulation Instance ---
sim = Simulation()

# --- Dash App ---
app = dash.Dash(__name__)
server = app.server

app.layout = html.Div([
    html.H1("Induced Demand Simulator", style={'textAlign': 'center', 'color': '#f0f0f0'}),
    
    html.Div([
        html.Div([
            html.H3("Stats", style={'color': '#f0f0f0'}),
            html.Div(id='stats-display', style={'color': '#f0f0f0', 'whiteSpace': 'pre-wrap'}),
            html.Hr(),
            html.H3("Controls", style={'color': '#f0f0f0'}),
            html.Button("Widen All Roads", id='btn-widen', n_clicks=0, style={'width': '100%', 'marginBottom': '10px', 'backgroundColor': '#2ecc71'}),
            html.Div([
                html.Button("N+", id='btn-n-plus', n_clicks=0), html.Button("N-", id='btn-n-minus', n_clicks=0),
                html.Button("E+", id='btn-e-plus', n_clicks=0), html.Button("E-", id='btn-e-minus', n_clicks=0),
            ], style={'display': 'flex', 'justifyContent': 'space-between', 'marginBottom': '5px'}),
            html.Div([
                html.Button("S+", id='btn-s-plus', n_clicks=0), html.Button("S-", id='btn-s-minus', n_clicks=0),
                html.Button("W+", id='btn-w-plus', n_clicks=0), html.Button("W-", id='btn-w-minus', n_clicks=0),
            ], style={'display': 'flex', 'justifyContent': 'space-between'}),
        ], style={'width': '20%', 'display': 'inline-block', 'verticalAlign': 'top', 'padding': '20px', 'backgroundColor': '#2c2c2c'}),
        
        html.Div([
            dcc.Graph(id='sim-graph', style={'height': '700px'}),
        ], style={'width': '75%', 'display': 'inline-block', 'verticalAlign': 'top'}),
    ]),
    
    dcc.Interval(id='interval-component', interval=500, n_intervals=0) # 500ms update
], style={'backgroundColor': '#1b1b1b', 'minHeight': '100vh'})

@app.callback(
    [Output('sim-graph', 'figure'),
     Output('stats-display', 'children')],
    [Input('interval-component', 'n_intervals'),
     Input('btn-widen', 'n_clicks'),
     Input('btn-n-plus', 'n_clicks'), Input('btn-n-minus', 'n_clicks'),
     Input('btn-e-plus', 'n_clicks'), Input('btn-e-minus', 'n_clicks'),
     Input('btn-s-plus', 'n_clicks'), Input('btn-s-minus', 'n_clicks'),
     Input('btn-w-plus', 'n_clicks'), Input('btn-w-minus', 'n_clicks')]
)
def update_simulation(n, btn_widen, n_p, n_m, e_p, e_m, s_p, s_m, w_p, w_m):
    ctx = dash.callback_context
    if ctx.triggered:
        button_id = ctx.triggered[0]['prop_id'].split('.')[0]
        if button_id == 'btn-widen':
            sim.widen_all()
        elif button_id == 'btn-n-plus': sim.adjust_lanes('north', 1)
        elif button_id == 'btn-n-minus': sim.adjust_lanes('north', -1)
        elif button_id == 'btn-e-plus': sim.adjust_lanes('east', 1)
        elif button_id == 'btn-e-minus': sim.adjust_lanes('east', -1)
        elif button_id == 'btn-s-plus': sim.adjust_lanes('south', 1)
        elif button_id == 'btn-s-minus': sim.adjust_lanes('south', -1)
        elif button_id == 'btn-w-plus': sim.adjust_lanes('west', 1)
        elif button_id == 'btn-w-minus': sim.adjust_lanes('west', -1)

    # Run simulation steps
    steps_per_frame = int(0.5 / DT) # 500ms worth of steps
    for _ in range(steps_per_frame):
        sim.step()

    # Build Figure
    fig = go.Figure()
    
    # Draw Road (Simplified as scatter points for edges)
    # In a real app, we'd optimize this to not redraw static parts, but Plotly sends full fig.
    # We can use shapes.
    
    # Draw Cars
    car_x = []
    car_y = []
    car_colors = []
    car_angles = []
    
    for c in sim.cars:
        lat_off = -(c.current_lane * LANE_WIDTH) - (LANE_WIDTH/2)
        (cx, cy), ang = sim.track.get_pos_and_angle(c.dist, lat_off)
        car_x.append(cx)
        car_y.append(cy)
        
        ratio = (c.speed / MAX_SPEED) if MAX_SPEED else 0.0
        car_colors.append(speed_to_color(ratio))
        car_angles.append(math.degrees(-ang)) # Plotly rotation is counter-clockwise? Need to check.
        # Tkinter angle 0 is right. Plotly marker angle 0 is up?
        # Let's assume standard math angle.
    
    fig.add_trace(go.Scatter(
        x=car_x, y=car_y,
        mode='markers',
        marker=dict(
            symbol='arrow-wide',
            size=15,
            color=car_colors,
            angle=car_angles
        ),
        name='Cars'
    ))
    
    # Draw Traffic Lights
    tl_x = []
    tl_y = []
    tl_colors = []
    for tl in sim.traffic_lights:
        offset = -(sim.track.max_lane_count() * LANE_WIDTH) - 5.0
        (cx, cy), _ = sim.track.get_pos_and_angle(tl.position, offset)
        tl_x.append(cx)
        tl_y.append(cy)
        color = "#2ecc71" if tl.state == "green" else ("#f1c40f" if tl.state == "yellow" else "#e74c3c")
        tl_colors.append(color)
        
    fig.add_trace(go.Scatter(
        x=tl_x, y=tl_y,
        mode='markers',
        marker=dict(size=20, color=tl_colors, line=dict(width=2, color='black')),
        name='Traffic Lights'
    ))

    fig.update_layout(
        xaxis=dict(range=[0, WIDTH], showgrid=False, zeroline=False, visible=False),
        yaxis=dict(range=[HEIGHT, 0], showgrid=False, zeroline=False, visible=False), # Invert Y to match Tkinter coords
        plot_bgcolor='#222',
        paper_bgcolor='#1b1b1b',
        margin=dict(l=0, r=0, t=0, b=0),
        showlegend=False
    )
    
    # Stats Text
    total_lanes = sum(sim.lane_counts.values())
    avg_speed_kmh = int(sim.avg_speed * 3.6)
    demand_pct = int(sim.demand * 100)
    
    stats = f"""
    Total Lanes: {total_lanes}
    (N:{sim.lane_counts['north']} E:{sim.lane_counts['east']} S:{sim.lane_counts['south']} W:{sim.lane_counts['west']})
    
    Traffic Speed: {avg_speed_kmh} km/h
    
    Driver Demand: {demand_pct}%
    
    Cars: {len(sim.cars)}
    """
    
    return fig, stats

if __name__ == '__main__':
    app.run_server(debug=True)
