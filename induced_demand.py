import tkinter as tk
import random
import math

WIDTH, HEIGHT = 1200, 700         # Window size
PIXELS_PER_M = 2.5                # How many pixels represent 1 meter (higher = zoom in)
LANE_WIDTH = 5                    # Lane width in meters

INITIAL_LANE_COUNTS = {           
    "north": 3,                   
    "east": 2,                    # Bottleneck       
    "south": 3,
    "west": 3,
}

BLOCK_WIDTH_M = 200.0
BLOCK_HEIGHT_M = 150.0
CORNER_RADIUS = 30.0              # Corner radius (meters) - bigger radius = gentler curves (less corner slowing)

FPS = 60
DT = 0.1 / FPS                    # Time step per frame (smaller DT = more stable physics. Increasae if you want to speed up simulator)
MAX_SPEED = 30.0                  # 30 meters per second, so ~108 km/h
CORNER_SPEED_LIMIT = 15.0         # Speed cap in corners (lower = more slowdowns, more queueing)
ACCEL = 2.0                       # Max acceleration in IDM (higher = faster recovery after jams)
BRAKING = 3.0                     # Comfortable braking in IDM (higher = drivers brake harder, can cause sharper waves)
SAFE_GAP = 1.5                    # Time headway: higher = drivers keep bigger gaps (reduces throughput)
MERGE_ZONE_M = 50.0               # Distance to merge before lane ends (bigger = earlier merging, fewer sudden merges)

BASE_DEMAND = 0.2                 # Baseline demand “level” (higher = more cars want to travel overall)
BASE_ARRIVAL_RATE = 0.2           # Base spawn rate (cars/sec-ish through the accumulator logic)
MAX_ARRIVAL_RATE = 3.5            # Max extra spawn rate contributed by demand (higher = faster traffic growth)
DEMAND_RISE_RATE = 0.1            # (Mostly unused in current logic) would control how quickly demand increases
DEMAND_FALL_RATE = 0.05           # (Mostly unused in current logic) would control how quickly demand decreases
SURGE_ON_WIDEN = 0.0              # Extra demand “spike” when roads widen (higher = immediate induced demand jump)
SURGE_DECAY = 0.25                # How fast that surge disappears (higher = surge fades faster)
THROUGHPUT_WINDOW = 60.0          # Window (seconds) for measuring throughput (cars/min) in HUD
CAR_CAP = 400                     # Maximum number of cars allowed in the simulator

TRAFFIC_LIGHT_CYCLE = 40.0        # Total cycle length for traffic ligths

BOTTLENECK_SIDE = "east"          # Which side is capped to create the bottleneck
BOTTLENECK_MAX_LANES = 2

TAU_DEMAND = 5.0                  # Timescale for demand to react to changes in travel time (bigger = slower reaction)
DEMAND_ELASTICITY = 2.5           # Sensitivity of demand to capacity/travel time (bigger = stronger induced demand)

# HUD Styling
HUD_BG = "#1b1b1b"  
HUD_TEXT = "#f0f0f0"     
HUD_SUBTEXT = "#9b9b9b"   
HUD_BAR_BG = "#2c2c2c"  
HUD_BAR_WIDTH = 220    
HUD_BAR_HEIGHT = 14 

# MOBIL Algorithm Parameters
MOBIL_POLITENESS = 0.3            # Higher = drivers care more about slowing others down (fewer aggressive changes)
MOBIL_THRESHOLD = 0.1             # Higher = lane change requires more benefit (fewer changes overall)
MOBIL_MAX_BRAKE = -4.0            # Safety limit: if a lane change forces too hard braking, it’s rejected
MOBIL_RIGHT_BIAS = 0.1            # Bias to keep right (higher = more “return right”, fewer left-lane campers)

def lerp_color(c1, c2, t):
    t = max(0.0, min(1.0, t))     # Clamp interpolation factor to [0, 1]
    return "#{:02x}{:02x}{:02x}".format(   # Convert interpolated RGB to hex string for Tkinter
        int(c1[0] + (c2[0] - c1[0]) * t),   # Red channel interpolation
        int(c1[1] + (c2[1] - c1[1]) * t),   # Green channel interpolation
        int(c1[2] + (c2[2] - c1[2]) * t),   # Blue channel interpolation
    )

def speed_to_color(ratio):
    ratio = max(0.0, min(1.0, ratio))
    if ratio < 0.5:                         # Low speeds: red -> yellow
        return lerp_color((231, 76, 60), (241, 196, 15), ratio / 0.5)
    return lerp_color((241, 196, 15), (46, 204, 113), (ratio - 0.5) / 0.5)  # High speeds: yellow -> green

# Intelligent Driver Model (IDM) acceleration calculation
def idm_acc(my_speed, gap, lead_speed, desired_speed, in_corner):
    limit = CORNER_SPEED_LIMIT if in_corner else desired_speed  # In corners, use corner cap; otherwise desired speed
    s_star = 2.0 + (my_speed * SAFE_GAP) + \
             (my_speed * (my_speed - lead_speed)) / (2 * math.sqrt(ACCEL * BRAKING))  # Desired dynamic gap (IDM)
    acc = ACCEL * (1 - (my_speed / max(0.1, limit))**4 - (s_star / max(0.1, gap))**2) # IDM acceleration command
    return acc  # Positive = speed up, negative = brake

# Traffic Light Class
class TrafficLight:
    def __init__(self, position, label, offset=0.0):
        self.position = position 
        self.label = label           
        self.offset = offset         
        self.state = "green"
        
    def update(self, sim_time):
        cycle_pos = ((sim_time + self.offset) % TRAFFIC_LIGHT_CYCLE) / TRAFFIC_LIGHT_CYCLE
        if cycle_pos < 0.8:                # 80% of cycle = green
            self.state = "green"
        elif cycle_pos < 0.9:              # 10% of cycle = yellow
            self.state = "yellow"
        else:                              # 10% of cycle = red
            self.state = "red"

class RoundRectTrack:
    def __init__(self, lane_counts):
        self.str_w = BLOCK_WIDTH_M                         # Width of rectangle straights (meters)
        self.str_h = BLOCK_HEIGHT_M                        # Height of rectangle straights (meters)
        self.arc_len = (math.pi * CORNER_RADIUS) / 2       # Quarter-circle length for each corner
        self.exit_len = 100.0                              # Extra “exit” segment to let cars finish
        self.set_lane_counts(lane_counts)                  # Store lane counts and compute max
        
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

        if dist < self.str_w:
            x = dist
            y = -CORNER_RADIUS - lateral_offset
            return self.screen(x, y), 0                     # angle 0 = pointing right
        dist -= self.str_w
        
        # Top-Right Arc
        if dist < self.arc_len:
            ang = -math.pi/2 + (dist/self.arc_len)*(math.pi/2)  # Sweep quarter circle
            r = CORNER_RADIUS + lateral_offset
            x = self.str_w + r * math.cos(ang)
            y = r * math.sin(ang)
            return self.screen(x, y), ang + math.pi/2
        dist -= self.arc_len
        
        # Right Straight
        if dist < self.str_h:
            x = self.str_w + CORNER_RADIUS + lateral_offset
            y = dist
            return self.screen(x, y), math.pi/2             # angle pi/2 = pointing down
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
            return self.screen(x, y), math.pi               # angle pi = pointing left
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
            return self.screen(x, y), -math.pi/2            # angle -pi/2 = pointing up
        dist -= self.str_h
        
        # Exit Straight
        x = -CORNER_RADIUS - lateral_offset
        y = -dist
        return self.screen(x, y), -math.pi/2
            
        return (0,0), 0                                     # Unreachable fallback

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
        self.length = 5.0                                   # Vehicle length (meters)
        self.last_lap_time = 0.0                            
        self.last_lane_change = -999.0                      
        
        self.target_lane = 0                                
        self.current_lane = 0.0                          
        
        self.desired_speed = random.gauss(MAX_SPEED, 2.0)   # Each driver has slightly different preferred speed determined by random gauss
        self.color = random.choice(["#e74c3c", "#3498db", "#f1c40f", "#8e44ad", "#2ecc71"])  

    def update(self, dt, lead_dist, lead_speed):
        diff = self.target_lane - self.current_lane         
        if abs(diff) > 0.01:
            self.current_lane += diff * 2.0 * dt            # Drift speed (higher = more lane changes)
        else:
            self.current_lane = self.target_lane            
            
        limit = CORNER_SPEED_LIMIT if self.track.is_in_corner(self.dist + 10) else self.desired_speed
        
        s_star = 2.0 + (self.speed * SAFE_GAP) + \
                 (self.speed * (self.speed - lead_speed)) / (2 * math.sqrt(ACCEL * BRAKING))
        
        acc = ACCEL * (1 - (self.speed / limit)**4 - (s_star / max(0.1, lead_dist))**2)
        
        # Larger ACCEL -> stronger acceleration (faster recovery after stops)
        # Larger SAFE_GAP -> more conservative following (lower flow, more congestion)
        # Larger BRAKING -> changes the dynamic gap term; can alter shockwave behavior
        
        self.speed += acc * dt                              
        self.speed = max(0.0, self.speed)                    
        
        scale = 1.0
        if self.track.is_in_corner(self.dist):
            lat_off = -(self.current_lane * LANE_WIDTH) - (LANE_WIDTH/2)
            r_car = max(1.0, CORNER_RADIUS + lat_off)        
            scale = CORNER_RADIUS / r_car                    # Inner lane travels less distance than outer lane
            
        self.dist += self.speed * dt * scale                
        
        if self.dist > self.track.total_len:              
            self.finished = True                           

    def plan_lane(self, neighbors):
        available = self.track.available_lanes(self.dist)    
        my_lane_front = neighbors.get(self.target_lane, (999,999))[1]  

        # Overtake Left
        if self.target_lane > 0:
            if my_lane_front < 20 and self.speed < self.desired_speed * 0.7:
                lr, lf = neighbors.get(self.target_lane - 1, (0,0))
                if lr > 15 and lf > 20:
                    if random.random() < 0.05: self.target_lane -= 1   
                    return

        # Return Right
        if self.target_lane < available - 1:
            rr, rf = neighbors.get(self.target_lane + 1, (0,0))
            if rf > 60 and rr > 20:
                if random.random() < 0.02: self.target_lane += 1

class Simulation:
    def __init__(self, root):
        self.root = root
        self.root.title("Natural Traffic Flow - Induced Demand")  
        self.root.configure(bg=HUD_BG)                            

        self.container = tk.Frame(root, bg=HUD_BG)                
        self.container.pack(fill="both", expand=True)
        
        self.hud_frame = tk.Frame(self.container, bg=HUD_BG, padx=12, pady=8) 
        self.hud_frame.pack(fill="x")

        self.canvas = tk.Canvas(self.container, width=WIDTH, height=HEIGHT, bg="#222", highlightthickness=0)
        self.canvas.pack()
        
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
        self.perceived_T = None                                   
        self.T0 = None                                            
        self.tau = TAU_DEMAND                                     
        self.elasticity = DEMAND_ELASTICITY                       
        
        self.traffic_lights = []                                  
        self.init_traffic_lights()                         
        
        self.history_max_len = 300                                # Increase it to have more history on the graph
        self.history = []                                        
        self.graph_update_timer = 0                              

        for _ in range(10): self.spawn_car()                      
            
        self.avg_speed = 0                                       
        self.demand = 0.5                                   
        self.bind_controls()                                      
        self.demand_mult_var = tk.DoubleVar(value=1.0)         
        self.build_hud()                                         

        self.loop()                                    

    def init_traffic_lights(self):                                      # Place traffic lights at the end of each straight segment
        pos1 = self.track.str_w                                         # End of north straight
        pos2 = self.track.str_w + self.track.arc_len + self.track.str_h # End of east straight
        pos3 = pos2 + self.track.arc_len + self.track.str_w             # End of south straight
        pos4 = pos3 + self.track.arc_len + self.track.str_h             # End of west straight
        
        self.traffic_lights = [
            TrafficLight(pos1, "N", offset=0.0),                
            TrafficLight(pos2, "E", offset=5.0),
            TrafficLight(pos3, "S", offset=10.0),
            TrafficLight(pos4, "W", offset=15.0)
        ]

    def enforce_bottleneck_cap(self):                                   # Bottleneck lane cap enforcement       
        if BOTTLENECK_SIDE in self.lane_counts:
            capped = min(max(1, self.lane_counts[BOTTLENECK_SIDE]), BOTTLENECK_MAX_LANES)
            self.lane_counts[BOTTLENECK_SIDE] = capped

    def bind_controls(self):                                            # Bindings
        self.root.bind("q", lambda e: self.adjust_lanes("north", 1))  
        self.root.bind("a", lambda e: self.adjust_lanes("north", -1))
        self.root.bind("w", lambda e: self.adjust_lanes("east", 1))   
        self.root.bind("s", lambda e: self.adjust_lanes("east", -1))  
        self.root.bind("e", lambda e: self.adjust_lanes("south", 1))  
        self.root.bind("d", lambda e: self.adjust_lanes("south", -1))  
        self.root.bind("r", lambda e: self.adjust_lanes("west", 1))  
        self.root.bind("f", lambda e: self.adjust_lanes("west", -1))  
        self.root.bind("<space>", lambda e: self.widen_all())     

    def build_hud(self):
        self.hud_frame.columnconfigure(0, weight=1)
        self.hud_frame.columnconfigure(1, weight=1)

        header = tk.Frame(self.hud_frame, bg=HUD_BG)
        header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        tk.Label(header, text="Omer Cetinkaya & Selcuk Oner", bg=HUD_BG, fg=HUD_TEXT, font=("Helvetica", 16, "bold")).pack(side="left")

        stats_frame = tk.Frame(self.hud_frame, bg=HUD_BG)
        stats_frame.grid(row=1, column=0, sticky="nw", padx=(0, 20))
        
        tk.Label(stats_frame, text="1. Road Capacity (Lanes)", bg=HUD_BG, fg="#3498db", font=("Helvetica", 10, "bold")).grid(row=0, column=0, sticky="w")
        self.lanes_label = tk.Label(stats_frame, text="--", bg=HUD_BG, fg=HUD_TEXT, font=("Helvetica", 12))
        self.lanes_label.grid(row=1, column=0, sticky="w", pady=(0, 10))

        tk.Label(stats_frame, text="2. Traffic Speed", bg=HUD_BG, fg="#f1c40f", font=("Helvetica", 10, "bold")).grid(row=2, column=0, sticky="w")
        self.speed_label = tk.Label(stats_frame, text="-- km/h", bg=HUD_BG, fg=HUD_TEXT, font=("Helvetica", 12))
        self.speed_label.grid(row=3, column=0, sticky="w", pady=(0, 10))

        tk.Label(stats_frame, text="3. Driver Demand", bg=HUD_BG, fg="#e74c3c", font=("Helvetica", 10, "bold")).grid(row=4, column=0, sticky="w")
        self.demand_value_label = tk.Label(stats_frame, text="--%", bg=HUD_BG, fg=HUD_TEXT, font=("Helvetica", 12))
        self.demand_value_label.grid(row=5, column=0, sticky="w")
        self.demand_status_label = tk.Label(stats_frame, text="", bg=HUD_BG, fg="#9b9b9b", font=("Helvetica", 10, "italic"))
        self.demand_status_label.grid(row=6, column=0, sticky="w", pady=(0, 10))

        controls_frame = tk.Frame(self.hud_frame, bg=HUD_BG)
        controls_frame.grid(row=1, column=1, sticky="ne")
        
        tk.Button(controls_frame, text="WIDEN ALL ROADS (Space)", command=self.widen_all, bg="#2ecc71", fg="black", font=("Helvetica", 11, "bold"), padx=10, pady=5).pack(anchor="e", pady=(0, 10))
        
        tk.Label(controls_frame, text="Individual Lanes:", bg=HUD_BG, fg=HUD_SUBTEXT).pack(anchor="e")
        tk.Label(controls_frame, text="N: q/a  E: w/s  S: e/d  W: r/f", bg=HUD_BG, fg=HUD_SUBTEXT, font=("Courier", 10)).pack(anchor="e", pady=(0, 10))

        self.throughput_label = tk.Label(controls_frame, text="Throughput: --", bg=HUD_BG, fg=HUD_SUBTEXT, font=("Helvetica", 10))
        self.throughput_label.pack(anchor="e")
        self.cars_label = tk.Label(controls_frame, text="Total Cars: --", bg=HUD_BG, fg=HUD_SUBTEXT, font=("Helvetica", 10))
        self.cars_label.pack(anchor="e")

        graph_frame = tk.Frame(self.hud_frame, bg=HUD_BG, pady=10)
        graph_frame.grid(row=2, column=0, columnspan=2, sticky="ew")
        
        tk.Label(graph_frame, text="History (Last 60s)", bg=HUD_BG, fg=HUD_SUBTEXT, font=("Helvetica", 9)).pack(anchor="w")
        self.graph_h = 100
        self.graph_w = 600
        self.graph_canvas = tk.Canvas(graph_frame, width=self.graph_w, height=self.graph_h, bg="#222", highlightthickness=1, highlightbackground="#444")
        self.graph_canvas.pack(fill="x", expand=True)
        
        legend = tk.Frame(graph_frame, bg=HUD_BG)
        legend.pack(fill="x", pady=(2,0))
        tk.Label(legend, text="— Speed (Yellow)", fg="#f1c40f", bg=HUD_BG, font=("Helvetica", 9)).pack(side="left", padx=10)
        tk.Label(legend, text="— Demand (Red)", fg="#e74c3c", bg=HUD_BG, font=("Helvetica", 9)).pack(side="left", padx=10)
        tk.Label(legend, text="— Capacity (Blue)", fg="#3498db", bg=HUD_BG, font=("Helvetica", 9)).pack(side="left", padx=10)

        divider = tk.Frame(self.hud_frame, bg="#2f2f2f", height=1)
        divider.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(10, 0))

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

    def update_hud(self):
        total_lanes = sum(self.lane_counts.values())               
        self.lanes_label.config(text=f"Total Lanes: {total_lanes}  (N:{self.lane_counts['north']} E:{self.lane_counts['east']} S:{self.lane_counts['south']} W:{self.lane_counts['west']})")
        
        avg_speed_kmh = int(self.avg_speed * 3.6)                   
        self.speed_label.config(text=f"{avg_speed_kmh} km/h")
        
        demand_pct = int(self.demand * 100)                         # Demand shown as percent
        self.demand_value_label.config(text=f"{demand_pct}%")
        
        status_text = "Stable"                                      # Default demand status
        status_color = "#9b9b9b"
        
        initial_lanes = sum(INITIAL_LANE_COUNTS.values())          
        current_lanes = sum(self.lane_counts.values())
        
        if current_lanes > initial_lanes:                         
             if self.demand_base < 0.8:                             # If demand not yet maxed
                 status_text = "INDUCING DEMAND (New Capacity...)"  # Showing induced-demand phase
                 status_color = "#f1c40f"
             else:
                 status_text = "Demand > Capacity"                  # Demand has caught up / overwhelmed
                 status_color = "#e74c3c"
        
        self.demand_status_label.config(text=status_text, fg=status_color)

        window_events = [t for t in self.lap_events if self.sim_time - t <= THROUGHPUT_WINDOW]
        self.lap_events = window_events
        throughput = len(window_events) * (60.0 / THROUGHPUT_WINDOW)  # cars/min
        self.throughput_label.config(text=f"Throughput: {throughput:.1f} cars/min")
        self.cars_label.config(text=f"Total Cars: {len(self.cars)}")

        self.graph_update_timer += 1
        if self.graph_update_timer >= 10:
            self.graph_update_timer = 0
            
            norm_speed = min(1.0, self.avg_speed / MAX_SPEED) if MAX_SPEED else 0  
            norm_demand = min(1.0, self.demand)                                     
            norm_lanes = min(1.0, total_lanes / 20.0)                              
            
            self.history.append((norm_speed, norm_demand, norm_lanes))              
            if len(self.history) > self.history_max_len:
                self.history.pop(0)                                         
            
            self.draw_graph()                                                   

    def draw_graph(self):
        self.graph_canvas.delete("all")
        if len(self.history) < 2:
            return

        w = self.graph_w
        h = self.graph_h
        n = len(self.history)
        step_x = w / self.history_max_len                   
        
        pad_y = 5                                           
        avail_h = h - 2 * pad_y                        

        self.graph_canvas.create_line(0, h/2, w, h/2, fill="#333", dash=(2,2))
        self.graph_canvas.create_line(0, h*0.25, w, h*0.25, fill="#333", dash=(2,2))
        self.graph_canvas.create_line(0, h*0.75, w, h*0.75, fill="#333", dash=(2,2))

        def get_y(val):
            val = max(0.0, min(1.0, val))                    
            return h - pad_y - (val * avail_h)              

        # Capacity (Blue) = normalized total lanes (supply signal)
        pts_lanes = []
        for i, (s, d, l) in enumerate(self.history):
            x = i * step_x
            y = get_y(l)
            pts_lanes.extend([x, y])
        if len(pts_lanes) > 2:
            self.graph_canvas.create_line(pts_lanes, fill="#3498db", width=2)

        # Speed (Yellow) = normalized avg speed (performance signal)
        pts_speed = []
        for i, (s, d, l) in enumerate(self.history):
            x = i * step_x
            y = get_y(s)
            pts_speed.extend([x, y])
        if len(pts_speed) > 2:
            self.graph_canvas.create_line(pts_speed, fill="#f1c40f", width=2)

        # Demand (Red) = normalized demand (pressure signal)
        pts_demand = []
        for i, (s, d, l) in enumerate(self.history):
            x = i * step_x
            y = get_y(d)
            pts_demand.extend([x, y])
        if len(pts_demand) > 2:
            self.graph_canvas.create_line(pts_demand, fill="#e74c3c", width=2)

    def spawn_car(self):
        c = Car(len(self.cars), self.track)                    
        c.dist = 0.0                                           
        c.speed = MAX_SPEED * 0.5                              # Give starting speed so cars don’t start at 0
        c.last_lap_time = self.sim_time                        
        lanes_here = self.track.available_lanes(c.dist)       
        c.target_lane = random.randint(0, lanes_here-1)        
        c.current_lane = float(c.target_lane)                 
        
        safe = True
        for other in self.cars:
            if abs(other.dist - c.dist) < 15 and other.target_lane == c.target_lane:
                safe = False                                   # Don’t spawn into a car in the same lane
        if safe:
            self.cars.append(c)                               

    def get_neighbors(self, subject):
        res = {}
        available = self.track.available_lanes(subject.dist)
        for l in range(available):
            best_f, best_r = 999.0, 999.0
            for other in self.cars:
                if other == subject: continue
                if abs(other.target_lane - l) < 0.5:
                    d = other.dist - subject.dist
                    if d > 0: best_f = min(best_f, d)         
                    else: best_r = min(best_r, abs(d))       
            res[l] = (best_r, best_f)
        return res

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

    def mobil_incentive(self, subject, curr_ctx, new_ctx):         # MOBIL lane change calculations

        in_corner = self.track.is_in_corner(subject.dist)
        curr_acc = idm_acc(subject.speed, curr_ctx["leader_gap"], curr_ctx["leader"].speed if curr_ctx["leader"] else MAX_SPEED, subject.desired_speed, in_corner)
        new_acc = idm_acc(subject.speed, new_ctx["leader_gap"], new_ctx["leader"].speed if new_ctx["leader"] else MAX_SPEED, subject.desired_speed, in_corner)

        if new_acc < MOBIL_MAX_BRAKE:                               # Safety: if the new lane forces the subject to brake too hard, reject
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

        # Prevent rapid “ping-pong” lane changes
        if not lane_ending and (self.sim_time - car.last_lane_change < 2.0):
            car.target_lane = car_lane
            return

        # Test left and right lane candidates
        for cand in [car_lane - 1, car_lane + 1]:
            if cand < 0 or cand >= avail:
                continue                                       
            
            if cand >= future_lanes:
                continue    # don’t change into a lane that will disappear soon

            new_ctx = self.lane_context(car, cand)           
            incentive, safety_ok = self.mobil_incentive(car, curr_ctx, new_ctx)
            
            # Bias for right-lane use
            if cand > car_lane:
                incentive += MOBIL_RIGHT_BIAS                
            elif cand < car_lane:
                incentive -= MOBIL_RIGHT_BIAS     
            
            if lane_ending:
                incentive += 50.0

            # Choose the best safe lane change
            if safety_ok and incentive > best_incentive:
                best_incentive = incentive
                best_lane = cand

        if best_lane != car_lane:
            car.last_lane_change = self.sim_time      
        car.target_lane = best_lane           

    def speed_at_distance(self, dist):
        best_gap = 999.0
        speed = MAX_SPEED
        for c in self.cars:
            d = c.dist - dist
            gap = abs(d)
            if gap < best_gap:
                best_gap = gap
                speed = c.speed
        return max(0.0, min(1.0, speed / MAX_SPEED)) if MAX_SPEED else 0.0

    def update_demand_logic(self):

        initial_lanes = sum(INITIAL_LANE_COUNTS.values())    
        current_lanes = sum(self.lane_counts.values())    
        
        expansion_ratio = current_lanes / max(1, initial_lanes) 
        
        baseline_demand_val = 0.25                            
        target_demand = baseline_demand_val * (expansion_ratio ** 2.5)
        # Increasing the exponent (2.5) makes induced demand stronger, demand grows faster
        # Decreasing it makes demand respond more weakly to capacity expansion
        
        rise_speed = 0.05                                       # how fast demand increases toward target
        fall_speed = 0.1                                        # how fast demand drops toward target
        
        if self.demand_base < target_demand:
            self.demand_base += rise_speed * DT               
        elif self.demand_base > target_demand:
            self.demand_base -= fall_speed * DT               
            
        self.demand_base = max(0.0, min(1.0, self.demand_base)) 

    def loop(self):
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

        arrival_rate = (BASE_ARRIVAL_RATE + (self.demand * MAX_ARRIVAL_RATE)) * self.demand_mult_var.get()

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

        self.update_hud()                                     
        self.draw()                                           
        self.root.after(int(1000*DT), self.loop)               

    def draw(self):
        self.canvas.delete("all")

        steps = 160                                            
        left_edge, right_edge = [], []                        
        lane_polylines = {i: [[]] for i in range(1, self.track.max_lane_count())}  
        
        for i in range(steps + 1):
            d = (self.track.total_len / steps) * i             
            count = self.track.lane_count_at(d)            
            
            left_pt, _ = self.track.get_pos_and_angle(d, 0) 
            
            right_off = -(count * LANE_WIDTH)                 
            right_pt, _ = self.track.get_pos_and_angle(d, right_off)
            
            left_edge.append(left_pt)                       
            right_edge.append(right_pt)

            available_here = self.track.available_lanes(d)   
            for lane_idx in range(1, self.track.max_lane_count()):
                if lane_idx < available_here:
                    offset_m = -(lane_idx * LANE_WIDTH)      
                    pt, _ = self.track.get_pos_and_angle(d, offset_m)
                    lane_polylines[lane_idx][-1].extend([pt[0], pt[1]])
                else:
                    if lane_polylines[lane_idx][-1]:
                        lane_polylines[lane_idx].append([])

        road_poly = []
        for pt in left_edge: road_poly.extend([pt[0], pt[1]])
        for pt in reversed(right_edge): road_poly.extend([pt[0], pt[1]])
        self.canvas.create_polygon(road_poly, fill="#444", outline="") 

        for lane_idx, segments in lane_polylines.items():
            for seg in segments:
                if len(seg) > 2:
                    self.canvas.create_line(seg, fill="#666", width=2, dash=(10,10))

        for c in self.cars:
            lat_off = -(c.current_lane * LANE_WIDTH) - (LANE_WIDTH/2)  
            (cx, cy), ang = self.track.get_pos_and_angle(c.dist, lat_off)
            
            w = 2.0 * PIXELS_PER_M                               # car width in pixels
            l = 4.5 * PIXELS_PER_M                               # car length in pixels
            
            cos_a, sin_a = math.cos(ang), math.sin(ang)          
            pts = [
                (cx - l/2*cos_a + w/2*sin_a, cy - l/2*sin_a - w/2*cos_a),
                (cx + l/2*cos_a + w/2*sin_a, cy + l/2*sin_a - w/2*cos_a),
                (cx + l/2*cos_a - w/2*sin_a, cy + l/2*sin_a + w/2*cos_a),
                (cx - l/2*cos_a - w/2*sin_a, cy - l/2*sin_a + w/2*cos_a)
            ]
            ratio = (c.speed / MAX_SPEED) if MAX_SPEED else 0.0  
            car_color = speed_to_color(ratio)                    # slow=red, fast=green
            self.canvas.create_polygon(pts, fill=car_color, outline="black")

        for tl in self.traffic_lights:
            offset = -(self.track.max_lane_count() * LANE_WIDTH) - 5.0  # place traffic lights
            (cx, cy), ang = self.track.get_pos_and_angle(tl.position, offset)
            
            color = "#2ecc71" if tl.state == "green" else ("#f1c40f" if tl.state == "yellow" else "#e74c3c")
            r = 6
            self.canvas.create_oval(cx-r, cy-r, cx+r, cy+r, fill=color, outline="black", width=2)

if __name__ == "__main__":
    root = tk.Tk()                
    app = Simulation(root)      
    root.mainloop()              