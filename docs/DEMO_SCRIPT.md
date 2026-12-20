# Demo video script (~2:30)

**0:00 What it is** - home page. "SmogLens estimates PM2.5 and AQI from ordinary outdoor photos, using optical physics, machine learning and AI agents."

**0:10 Input + metadata** - add photos, badges. "Each photo's capture time, GPS, camera and editing software are checked: photos must come from one place and one moment; duplicates are caught by perceptual hash; old but consistent photos switch to historical mode with archived weather."

**0:30 Scene Analyst** - Analyze, agent steps. "A vision-language model returns structured data per photo: outdoor, depth, lighting, glass, smoke or fog."

**0:45 Physics** - Haze map, Clean air slider. "Atmospheric scattering model: depth map + dark-channel transmission -> extinction coefficient -> PM2.5. Inverting the model reconstructs the clean-air view."

**1:15 Ensemble** - estimator bars. "Physics, a distance-free haze index, the AI visual grade and a trained gradient-boosting model, combined by inverse variance with humidity correction for fog."

**1:35 Fusion** - evidence weights, verifier. "Fused with live weather, an atmospheric forecast and the nearest station by Bayesian inverse-variance weighting; a reasoning agent resolves conflicts; scans near stations self-calibrate the system."

**1:55 Output** - gauge, insights, health tiles, activity guide. "AQI with an uncertainty range, a guarded explanation, WHO multiple, cigarette equivalent, activity guide and forecast trend."

**2:12 Map + Ask** - "Every scan builds a crowd smog map you can query in natural language."

**2:25 Close** - "SmogLens: physics, machine learning and AI, turning any photo into an air-quality reading."
