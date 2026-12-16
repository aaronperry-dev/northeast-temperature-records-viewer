"""Where the Northeast ThreadEx stations are.  ACIS lists the threaded stations (BOSthr, ...) with no coordinates, so they are kept here, keyed by the id without 'thr'.
Most are the airport or observatory the thread is named for (taken from the ACIS station with the same FAA code); the ones marked ~ have no such station and are placed by hand,
good to a mile or two, which is plenty for a marker on a regional map.  A threaded station that is not in this table is still found by build.py (it tries the FAA-code match), so a new one is not lost.
"""

# code: (state, name as ACIS gives it, (lat, lon))
LOCATIONS = {
    "BDL": ("CT", "Hartford Area", (41.9374, -72.682)),
    "BDR": ("CT", "Bridgeport Area", (41.1642, -73.1266)),
    "DCA": ("DC", "Washington Area", (38.8472, -77.0345)),  # ~ placed by hand
    "GED": ("DE", "Georgetown Area", (38.6897, -75.3625)),
    "ILG": ("DE", "Wilmington Area", (39.6744, -75.6057)),
    "BAF": ("MA", "Westfield Area", (42.16, -72.7125)),
    "BOS": ("MA", "Boston Area", (42.3606, -71.0097)),
    "MQE": ("MA", "Milton Area", (42.2123, -71.1137)),  # ~ placed by hand
    "ORH": ("MA", "Worcester Area", (42.2706, -71.8731)),
    "BWI": ("MD", "Baltimore Area", (39.1733, -76.6841)),
    "DMH": ("MD", "Baltimore Downtown Area", (39.2814, -76.6111)),
    "HGR": ("MD", "Hagerstown Area", (39.7062, -77.7304)),
    "NAK": ("MD", "Annapolis Area", (38.9833, -76.4833)),  # ~ placed by hand
    "SBY": ("MD", "Salisbury Area", (38.3409, -75.5132)),
    "BGR": ("ME", "Bangor Area", (44.7979, -68.8185)),
    "CAR": ("ME", "Caribou Area", (46.8705, -68.0172)),
    "MLT": ("ME", "Millinocket Area", (45.6478, -68.6924)),
    "PWM": ("ME", "Portland Area", (43.6424, -70.3044)),
    "CON": ("NH", "Concord Area", (43.2049, -71.5026)),
    "MHT": ("NH", "Manchester Area", (42.9296, -71.4356)),
    "55N": ("NJ", "Atlantic City Marina Area", (39.3783, -74.4183)),  # ~ placed by hand
    "ACY": ("NJ", "Atlantic City Area", (39.452, -74.567)),
    "BELN4": ("NJ", "Belvidere Area", (40.8328, -75.0766)),  # ~ placed by hand
    "EWR": ("NJ", "Newark Area", (40.6827, -74.1693)),
    "NBRN4": ("NJ", "New Brunswick Area", (40.4797, -74.4375)),  # ~ placed by hand
    "TTN": ("NJ", "Trenton Area", (40.2768, -74.8159)),
    "ALB": ("NY", "Albany Area", (42.7472, -73.7991)),
    "BGM": ("NY", "Binghamton Area", (42.2068, -75.9799)),
    "BUF": ("NY", "Buffalo Area", (42.94, -78.7361)),
    "GFL": ("NY", "Glens Falls Area", (43.3385, -73.6102)),
    "ISP": ("NY", "Islip Area", (40.7939, -73.1018)),
    "JFK": ("NY", "New York-Kennedy Airport Area", (40.6392, -73.7639)),
    "JSTN6": ("NY", "Jamestown Area", (42.097, -79.2353)),  # ~ placed by hand
    "LGA": ("NY", "New York-LGA Area", (40.7794, -73.8803)),
    "NCBN6": ("NY", "Newcomb Area", (43.9686, -74.1699)),  # ~ placed by hand
    "NYC": ("NY", "New York-Central Park Area", (40.779, -73.9692)),  # ~ placed by hand
    "OSWN6": ("NY", "Oswego Area", (43.4553, -76.5105)),  # ~ placed by hand
    "PBG": ("NY", "Plattsburgh Area", (44.6392, -73.4631)),
    "POU": ("NY", "Poughkeepsie Area", (41.6257, -73.8816)),
    "PTDN6": ("NY", "Fredonia Area", (42.4333, -79.3333)),  # ~ placed by hand
    "ROC": ("NY", "Rochester Area", (43.1172, -77.6754)),
    "SLK": ("NY", "Saranac Lake Area", (44.3928, -74.2029)),
    "SYR": ("NY", "Syracuse Area", (43.1111, -76.1038)),
    "ABE": ("PA", "Allentown Area", (40.6498, -75.4477)),
    "AVP": ("PA", "Avoca Area", (41.3335, -75.7227)),  # ~ placed by hand
    "ERI": ("PA", "Erie Area", (42.0803, -80.1824)),
    "IPT": ("PA", "Williamsport Area", (41.243, -76.9217)),
    "MDT": ("PA", "Middletown-Harrisburg Area", (40.1962, -76.7725)),
    "MPO": ("PA", "Mount Pocono Area", (41.1368, -75.3771)),
    "PFIP1": ("PA", "Philadelphia Center City Area", (39.9526, -75.1652)),  # ~ placed by hand
    "PHL": ("PA", "Philadelphia Area", (39.8733, -75.2268)),
    "PIT": ("PA", "Pittsburgh Area", (40.4846, -80.2145)),
    "RDG": ("PA", "Reading Area", (40.3163, -75.9887)),
    "PVD": ("RI", "Providence Area", (41.7225, -71.4325)),
    "BTV": ("VT", "Burlington Area", (44.4682, -73.1499)),
}
