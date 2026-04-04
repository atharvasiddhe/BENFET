# BENFET ML Modules: Complete Explanation

## Overview
The BENFET ML system creates two critical files during training:
- **`classifier.pkl`** - The trained Random Forest model that makes predictions
- **`scaler.pkl`** - The data preprocessor that normalizes features

This document explains **where the dataset comes from**, **how it's processed**, and **how these files are created**.

---

## Part 1: Data Pipeline Overview

```
┌────────────────────────────────────────────────────────────────┐
│                   ML TRAINING PIPELINE                         │
├────────────────────────────────────────────────────────────────┤
│                                                                │
│  Step 1: Generate Synthetic Dataset                           │
│  ────────────────────────────────────────                     │
│  ✓ 8 Behavioral Profiles (defined in dataset_generator.py)    │
│  ✓ 200 samples per profile = 1600 total samples               │
│  ✓ 78 features per sample (behavioral, NO IP addresses)       │
│  └─→ OUTPUT: DataFrame with 1600 rows × 79 columns           │
│                                                                │
│  Step 2: Data Preprocessing & Scaling                         │
│  ─────────────────────────────────────                        │
│  ✓ Clean missing/infinite values                              │
│  ✓ StandardScaler normalization (mean=0, std=1)              │
│  ✓ Fit scaler on training data                                │
│  └─→ OUTPUT: X (scaled features), y (labels)                  │
│                                                                │
│  Step 3: Train Classifier                                     │
│  ──────────────────────                                       │
│  ✓ Random Forest: 100 trees, balanced class weights           │
│  ✓ 5-fold cross-validation                                    │
│  ✓ Compute feature importances                                │
│  └─→ OUTPUT: Trained classifier object                        │
│                                                                │
│  Step 4: Save Models                                          │
│  ────────────────────                                         │
│  ✓ Pickle classifier → classifier.pkl                         │
│  ✓ Pickle scaler → scaler.pkl                                 │
│  ✓ Save metadata → metadata.json                              │
│  └─→ OUTPUT: models/current/ directory                        │
│                                                                │
└────────────────────────────────────────────────────────────────┘
```

---

## Part 2: Data Source - Synthetic Dataset Generation

### Where Does the Data Come From?

The dataset is **synthetic and profile-based**. It's NOT collected from real PCAP files during training. Instead:

1. **Behavioral Profiles** - 8 different user/device archetypes are defined with realistic feature ranges
2. **Random Sampling** - Each profile's feature ranges are sampled randomly
3. **Realistic Distributions** - Features follow realistic relationships (e.g., video streaming has very low IAT, high packets/sec)

### The 8 Behavioral Profiles

Located in `ml/dataset_generator.py`, profiles represent different types of network behavior:

```python
USER_PROFILES = {
    'web_browser': {...},          # Normal web browsing: moderate traffic
    'video_streamer': {...},       # YouTube/Netflix: high bitrate, low IAT
    'email_client': {...},         # Mail app: bursty, moderate volume
    'gaming': {...},               # Game client: low latency, balanced bidirectional
    'malware_c2': {...},           # C2 beacon: infrequent, irregular
    'file_transfer': {...},        # FTP/rsync: massive packets, high throughput
    'iot_device': {...},           # Smart home: rare, periodic pings
    'vpn_user': {...},             # VPN tunnel: encrypted, obfuscated patterns
}
```

### Profile Definition Example: web_browser

```python
'web_browser': {
    # TEMPORAL CHARACTERISTICS (21 features)
    'iat_mean': (0.01, 0.5),           # Inter-arrival time: 10-500ms (human-like clicks)
    'iat_std': (0.005, 0.2),           # IAT variance
    'fwd_iat_ratio': (0.5, 1.5),       # Forward vs overall IAT ratio
    'bwd_iat_ratio': (0.8, 2.0),       # Backward vs overall IAT ratio
    'active_ratio': (0.3, 0.7),        # Time with data vs idle
    'idle_ratio': (1.0, 5.0),          # Idle time multiplier
    
    # SPATIAL CHARACTERISTICS (24 features)
    'fwd_pkt_len_mean': (100, 500),    # Forward packet size: 100-500 bytes (HTTP requests)
    'fwd_pkt_len_std': (30, 150),      # Forward packet variance
    'bwd_pkt_len_mean': (300, 1200),   # Backward packet size: 300-1200 bytes (HTTP responses)
    'bwd_pkt_len_std': (100, 400),     # Backward packet variance
    'fwd_bwd_pkt_ratio': (0.6, 1.5),   # Forward:Backward packet count ratio
    'spl_base': (100, 600),            # Sequence of Packet Length (first 10 packets base)
    
    # VOLUMETRIC CHARACTERISTICS (8 features)
    'down_up_ratio': (2.0, 8.0),       # Download:Upload ratio (more download for web)
    'packets_per_second': (10, 80),    # Throughput: 10-80 pkt/sec
    'burst_count': (2, 8),             # Number of traffic bursts
    'burst_avg_size': (5, 15),         # Average packets per burst
    
    # TCP/IP FLAGS (14 features)
    'init_win_fwd': (8192, 65535),     # TCP initial window size (forward)
    'init_win_bwd': (14600, 65535),    # TCP initial window size (backward)
    'ttl_mean': (50, 64),              # Time-to-Live: 50-64 hops
    'syn_ratio': (0.01, 0.05),         # Ratio of SYN flags: 1-5%
    'fin_ratio': (0.005, 0.02),        # Ratio of FIN flags: 0.5-2%
    'ack_ratio': (0.3, 0.8),           # Ratio of ACK flags: 30-80%
    'psh_ratio': (0.1, 0.4),           # Ratio of PUSH flags: 10-40%
    
    # ENCRYPTED/TLS (11 features)
    'tls_prob': 0.7,                   # 70% probability of TLS connection
    'tls_ciphersuites': (10, 30),      # 10-30 supported ciphers
    'tls_extensions': (5, 15),         # 5-15 TLS extensions
    'tls_handshake_ms': (20, 200),     # TLS handshake: 20-200ms
    'tls_version': (4, 5),             # TLS 1.2 or 1.3
}
```

---

## Part 3: Dataset Generation Code Walkthrough

### Step 3.1: Generate Dataset Function

**File:** `ml/dataset_generator.py`

```python
def generate_dataset(n_samples_per_profile=200, profiles=None, random_state=42):
    """
    Generate a synthetic behavioral feature dataset.
    
    Args:
        n_samples_per_profile: 200 samples per profile (default)
        profiles: List of profile names (None = use all 8 profiles)
        random_state: Seed for reproducibility
    
    Returns:
        DataFrame with 1600 rows (8 profiles × 200 samples) and 79 columns
        (78 features + 1 label column)
    """
    np.random.seed(random_state)
    
    if profiles is None:
        profiles = list(USER_PROFILES.keys())  # All 8 profiles
    
    all_rows = []
    
    # For each profile (web_browser, video_streamer, etc.)
    for profile_name in profiles:
        profile = USER_PROFILES[profile_name]
        
        # Generate 200 samples for this profile
        for _ in range(n_samples_per_profile):
            row = _generate_sample(profile, profile_name)
            all_rows.append(row)
    
    # Convert to DataFrame
    df = pd.DataFrame(all_rows)
    
    # Shuffle to randomize order
    df = df.sample(frac=1, random_state=random_state).reset_index(drop=True)
    
    return df

# OUTPUT EXAMPLE:
# │ index │ flow_duration │ iat_mean │ iat_std │ ... │ tls_ja3_numeric │ label          │
# ├───────┼───────────────┼──────────┼─────────┼─────┼─────────────────┼────────────────┤
# │   0   │     45.23     │  0.0234  │ 0.0145  │ ... │      5847       │ video_streamer │
# │   1   │    120.45     │  0.3421  │ 0.1203  │ ... │      3290       │ web_browser    │
# │   2   │     15.12     │  12.3045 │ 8.4321  │ ... │         0       │ malware_c2     │
# │  ...  │      ...      │   ...    │   ...   │ ... │       ...       │     ...        │
# │ 1599  │     78.90     │  0.0123  │ 0.0067  │ ... │      4120       │ email_client   │
```

### Step 3.2: Generate Single Sample

**File:** `ml/dataset_generator.py`

```python
def _generate_sample(profile, label):
    """
    Generate ONE sample from a profile's parameter ranges.
    
    EXAMPLE: Generate one 'web_browser' sample
    """
    
    # ─────────────────────────────────────────────────────────
    # STEP 1: Extract base parameters from profile ranges
    # ─────────────────────────────────────────────────────────
    
    def _rand(key, default=(0, 0)):
        """Helper to sample uniformly from a range"""
        val = profile.get(key, default)
        if isinstance(val, tuple):
            return np.random.uniform(val[0], val[1])  # Random value in range
        return val
    
    # Sample from ranges
    iat_mean = _rand('iat_mean')           # e.g., 0.234 (sampled from 0.01-0.5)
    iat_std = _rand('iat_std')             # e.g., 0.087 (sampled from 0.005-0.2)
    fwd_iat_ratio = _rand('fwd_iat_ratio') # e.g., 1.203 (sampled from 0.5-1.5)
    bwd_iat_ratio = _rand('bwd_iat_ratio') # e.g., 1.532 (sampled from 0.8-2.0)
    
    # ... (sample all other parameters similarly)
    
    # ─────────────────────────────────────────────────────────
    # STEP 2: Derive realistic feature values from parameters
    # ─────────────────────────────────────────────────────────
    
    # Example: Generate total_packets and flow_duration
    total_packets = int(np.random.uniform(50, 5000))     # e.g., 342 packets
    flow_duration = total_packets / max(pps, 0.01)       # e.g., 342/45 = 7.6 seconds
    
    # Split into forward and backward
    total_fwd = int(total_packets * fwd_bwd_ratio / (1 + fwd_bwd_ratio))
    total_bwd = total_packets - total_fwd
    
    # Calculate bytes from packet counts and sizes
    total_fwd_bytes = int(total_fwd * fwd_pkt_mean)      # e.g., 245 * 312 = 76,440 bytes
    total_bwd_bytes = int(total_bwd * bwd_pkt_mean)      # e.g., 97 * 856 = 83,032 bytes
    
    # Sequence of Packet Lengths (first 10 packet sizes)
    spl = [max(40, int(spl_base + np.random.normal(0, fwd_pkt_std))) for _ in range(10)]
    # e.g., [324, 298, 312, 335, 289, 301, 318, 306, 294, 310]
    
    # Active and idle time statistics
    active_mean = iat_mean * active_ratio      # e.g., 0.234 * 0.45 = 0.105 seconds
    idle_mean = iat_mean * idle_ratio          # e.g., 0.234 * 2.34 = 0.548 seconds
    
    # TLS characteristics
    has_tls = np.random.random() < profile.get('tls_prob', 0)  # e.g., True (70% chance)
    tls_cs = int(_rand('tls_ciphersuites')) if has_tls else 0   # e.g., 18
    tls_ext = int(_rand('tls_extensions')) if has_tls else 0    # e.g., 11
    tls_hs = _rand('tls_handshake_ms') if has_tls else 0        # e.g., 87.3
    
    # ─────────────────────────────────────────────────────────
    # STEP 3: Create row dictionary with all 78 features + label
    # ─────────────────────────────────────────────────────────
    
    return {
        # TEMPORAL (20)
        'flow_duration': 7.6,
        'iat_mean': 0.234,
        'iat_std': 0.087,
        'iat_min': 0.008,
        'iat_max': 0.742,
        'fwd_iat_mean': 0.281,
        'fwd_iat_std': 0.105,
        'fwd_iat_min': 0.004,
        'fwd_iat_max': 0.903,
        'bwd_iat_mean': 0.358,
        'bwd_iat_std': 0.133,
        'bwd_iat_min': 0.006,
        'bwd_iat_max': 1.245,
        'active_time_mean': 0.105,
        'active_time_std': 0.034,
        'active_time_min': 0.012,
        'active_time_max': 0.187,
        'idle_time_mean': 0.548,
        'idle_time_std': 0.203,
        'idle_time_min': 0.1,
        'idle_time_max': 1.834,
        
        # SPATIAL (24)
        'total_fwd_packets': 245,
        'total_bwd_packets': 97,
        'total_fwd_bytes': 76440,
        'total_bwd_bytes': 83032,
        'fwd_pkt_len_mean': 312.0,
        'fwd_pkt_len_std': 45.3,
        'fwd_pkt_len_min': 40,
        'fwd_pkt_len_max': 520,
        'bwd_pkt_len_mean': 856.0,
        'bwd_pkt_len_std': 234.5,
        'bwd_pkt_len_min': 40,
        'bwd_pkt_len_max': 1200,
        'avg_packet_size': 612.3,
        'pkt_len_variance': 4532.1,
        'spl_1': 324, 'spl_2': 298, 'spl_3': 312, 'spl_4': 335, 'spl_5': 289,
        'spl_6': 301, 'spl_7': 318, 'spl_8': 306, 'spl_9': 294, 'spl_10': 310,
        
        # VOLUMETRIC (8)
        'flow_bytes_per_sec': 20934.2,
        'flow_packets_per_sec': 45.0,
        'down_up_ratio': 1.086,
        'fwd_bwd_packet_ratio': 2.526,
        'burst_count': 5,
        'burst_avg_size': 68.4,
        'burst_avg_duration': 1.234,
        'burst_total_packets': 342,
        
        # TCP/IP & FLAGS (14)
        'init_win_fwd': 32768,
        'init_win_bwd': 65535,
        'fwd_header_len': 60,
        'bwd_header_len': 60,
        'fin_flag_count': 3,
        'syn_flag_count': 2,
        'rst_flag_count': 0,
        'psh_flag_count': 95,
        'ack_flag_count': 237,
        'urg_flag_count': 0,
        'ttl_mean': 57.3,
        'ttl_std': 2.1,
        'dns_query_count': 12,
        'total_packets': 342,
        
        # ENCRYPTED/TLS (11)
        'tls_num_ciphersuites': 18,
        'tls_num_extensions': 11,
        'tls_handshake_duration': 87.3,
        'tls_version': 5,          # TLS 1.3
        'tls_has_sni': 1,
        'tls_ext_lengths_mean': 34.5,
        'tls_ext_lengths_std': 12.1,
        'tls_cipher_entropy': 7.234,
        'tls_is_resumed': 0,
        'tls_has_ja3': 1,
        'tls_ja3_numeric': 5847,
        
        'label': 'web_browser',    # The class label
    }
```

---

## Part 4: Data Preprocessing - Feature Scaling

### Step 4.1: The Preprocessor Class

**File:** `ml/preprocessor.py`

```python
class Preprocessor:
    """Normalizes 78-feature vectors using StandardScaler."""
    
    def __init__(self):
        self.scaler = StandardScaler()  # sklearn's StandardScaler
        self.is_fitted = False
    
    def fit_transform(self, df):
        """
        TRAINING PHASE:
        1. Clean the input DataFrame (remove missing/infinite values)
        2. Fit the scaler on the training data
        3. Transform the training data
        4. Return scaled features (X) and labels (y)
        """
        # Clean the data
        df = self._clean(df)
        
        # Extract labels
        y = df['label'].values if 'label' in df.columns else None
        
        # Extract only the 78 feature columns (in fixed order)
        X = df[FEATURE_COLUMNS].values  # Shape: (1600, 78)
        
        # FIT and TRANSFORM on training data
        # This computes mean and std for each feature across all training samples
        X = self.scaler.fit_transform(X)
        
        self.is_fitted = True
        return X, y
    
    def transform(self, df):
        """
        INFERENCE PHASE:
        Apply the FITTED scaler to new data (without refitting).
        This ensures consistent normalization between training and inference.
        """
        if not self.is_fitted:
            raise RuntimeError("Preprocessor not fitted. Call fit_transform() first.")
        
        df = self._clean(df)
        X = df[FEATURE_COLUMNS].values
        
        # Transform using the FITTED scaler
        # Uses the mean and std from training data, not from this new data
        return self.scaler.transform(X)
    
    def _clean(self, df):
        """Handle missing and infinite values."""
        df = df.copy()
        
        # Ensure all 78 feature columns exist
        for col in FEATURE_COLUMNS:
            if col not in df.columns:
                df[col] = 0
        
        # Replace infinity with NaN, then fill NaN with 0
        df[FEATURE_COLUMNS] = df[FEATURE_COLUMNS].replace([np.inf, -np.inf], np.nan)
        df[FEATURE_COLUMNS] = df[FEATURE_COLUMNS].fillna(0)
        
        return df
    
    def save(self, path=None):
        """Pickle the scaler to disk."""
        if path is None:
            path = os.path.join(MODELS_FOLDER, 'scaler.pkl')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            pickle.dump(self.scaler, f)  # Pickle the sklearn scaler object
    
    def load(self, path=None):
        """Unpickle the scaler from disk."""
        if path is None:
            path = os.path.join(MODELS_FOLDER, 'scaler.pkl')
        with open(path, 'rb') as f:
            self.scaler = pickle.load(f)  # Restore the scaler object
        self.is_fitted = True
```

### Step 4.2: StandardScaler - How It Works

**What the scaler does:**

```
TRAINING DATA (example with 3 samples, 3 features):
┌─────────────────────────────────────────────────┐
│ flow_duration │ iat_mean    │ delay              │
├────────────────┼─────────────┼────────────────────┤
│ 10.0          │ 0.5         │ 1000               │
│ 20.0          │ 1.0         │ 2000               │
│ 30.0          │ 1.5         │ 3000               │
└─────────────────────────────────────────────────┘

StandardScaler COMPUTES for each feature:
  mean = (10 + 20 + 30) / 3 = 20.0
  std = sqrt(((10-20)² + (20-20)² + (30-20)²) / 3) = 8.165
  
NORMALIZED (zero mean, unit variance):
  x_normalized = (x - mean) / std
  
TRAINING DATA AFTER SCALING:
┌────────────────────────────────────────────────────────────┐
│ flow_duration │ iat_mean      │ delay                      │
├─────────────┬──────────────┬──────────────────────────────┤
│ -1.225      │ -1.225       │ -1.225                       │
│  0.000      │  0.000       │  0.000                       │
│  1.225      │  1.225       │  1.225                       │
└────────────────────────────────────────────────────────────┘

MEAN NORMALIZATION PARAMETERS SAVED IN scaler.pkl:
  - Feature 1: mean=20.0, std=8.165
  - Feature 2: mean=1.0, std=0.408
  - Feature 3: mean=2000, std=816.5
  
INFERENCE (when using the model later):
  New sample: [25.0, 1.2, 2500]
  
  Normalized using SAVED parameters:
  x_1 = (25 - 20) / 8.165 = 0.612
  x_2 = (1.2 - 1.0) / 0.408 = 0.490
  x_3 = (2500 - 2000) / 816.5 = 0.612
```

---

## Part 5: Training the Classifier

### Step 5.1: Random Forest Classifier

**File:** `ml/classifier.py`

```python
class BehavioralClassifier:
    """Random Forest classifier with 100 decision trees."""
    
    def __init__(self, n_estimators=100, max_depth=None, random_state=42):
        self.model = RandomForestClassifier(
            n_estimators=100,          # 100 decision trees
            max_depth=None,            # Unlimited tree depth
            random_state=42,           # Reproducible shuffling
            n_jobs=-1,                 # Use all CPU cores
            class_weight='balanced',   # Handle imbalanced classes
        )
        self.is_trained = False
        self.class_labels = None
    
    def train(self, X, y):
        """
        TRAINING:
        
        INPUT:
          X: (1600, 78) numpy array of scaled features
          y: (1600,) numpy array of labels ['web_browser', 'video_streamer', ...]
        
        PROCESS:
          1. Fit the Random Forest on training data
          2. Compute training accuracy
          3. Run 5-fold cross-validation
          4. Store class labels and metrics
        """
        # Fit the 100-tree ensemble
        self.model.fit(X, y)
        self.is_trained = True
        self.class_labels = list(self.model.classes_)  # e.g., ['video_streamer', 'web_browser', ...]
        
        # Training accuracy (on full training set)
        train_accuracy = self.model.score(X, y)  # e.g., 0.9847
        
        # 5-fold cross-validation
        cv_scores = cross_val_score(self.model, X, y, cv=5, scoring='accuracy')
        # e.g., [0.98, 0.97, 0.99, 0.98, 0.96]
        
        return {
            'train_accuracy': round(train_accuracy, 4),      # e.g., 0.9847
            'cv_mean_accuracy': round(cv_scores.mean(), 4),  # e.g., 0.9760
            'cv_std': round(cv_scores.std(), 4),             # e.g., 0.0095
            'n_samples': len(y),                             # 1600
            'n_classes': len(set(y)),                        # 8
            'class_labels': self.class_labels,               # ['video_streamer', 'web_browser', ...]
        }
    
    def predict_with_details(self, X):
        """
        INFERENCE:
        
        INPUT:
          X: (n_samples, 78) numpy array of SCALED features
        
        PROCESS:
          1. Feed X through all 100 trees
          2. Average predictions from all trees
          3. Get probability for each class
          4. Return top prediction + confidence
        """
        # Predict class labels
        predictions = self.model.predict(X)  # Shape: (n_samples,)
        
        # Get probabilities (average across 100 trees)
        probabilities = self.model.predict_proba(X)  # Shape: (n_samples, 8)
        # Example: [[0.02, 0.96, 0.01, 0.00, 0.01, 0.00, 0.00, 0.00]]
        
        results = []
        for i in range(len(X)):
            # Build probability dict for each class
            prob_dict = {
                label: round(float(prob), 4)
                for label, prob in zip(self.class_labels, probabilities[i])
            }
            # Example:
            # {
            #   'cryptominer': 0.0234,
            #   'malware_c2': 0.0120,
            #   'video_streamer': 0.9612,
            #   'web_browser': 0.0034,
            #   ...
            # }
            
            results.append({
                'prediction': str(predictions[i]),           # 'video_streamer'
                'confidence': round(float(np.max(probabilities[i])), 4),  # 0.9612
                'probabilities': prob_dict,
            })
        
        return results
    
    def save(self, path=None):
        """Pickle the trained model to disk."""
        if path is None:
            path = os.path.join(MODELS_FOLDER, 'classifier.pkl')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            pickle.dump(self.model, f)  # Pickle the sklearn RandomForest object
    
    def load(self, path=None):
        """Unpickle the trained model from disk."""
        if path is None:
            path = os.path.join(MODELS_FOLDER, 'classifier.pkl')
        with open(path, 'rb') as f:
            self.model = pickle.load(f)  # Restore the model object
        self.is_trained = True
```

### Step 5.2: Random Forest Trees Example

```
             DECISION TREE EXAMPLE (simplified)
             
                         Root: iat_mean <= 0.5?
                              /                  \
                        YES /                      \ NO
                          /                          \
             Internal Node:                    Internal Node:
             packets_per_sec <= 100?           dns_query_count <= 5?
              /            \                      /            \
            YES            NO                   YES            NO
            /                \                  /                \
         Leaf:            Leaf:             Leaf:              Leaf:
         video_        file_transfer      web_browser        malware_c2
         streamer      

With Random Forest, 100 of these trees are trained on RANDOM subsets
of data and features. The final prediction is the MAJORITY VOTE:

EXAMPLE PREDICTION:
  Input: [iat_mean=0.23, packets_per_sec=85, dns_query_count=7]
  
  Tree 1 predicts: web_browser
  Tree 2 predicts: email_client
  Tree 3 predicts: web_browser
  ... (97 more trees)
  Tree 100 predicts: web_browser
  
  VOTES: web_browser=87, email_client=8, video_streamer=5
  
  FINAL PREDICTION: web_browser (87% confidence)
```

---

## Part 6: Saving the Models

### Step 6.1: Model Manager - Save Process

**File:** `ml/model_manager.py`

```python
def save_model(classifier, preprocessor, name=None, metadata=None):
    """
    Save both the classifier and preprocessor to disk.
    
    SAVES TO: models/current/ (single model, overwrites previous)
    """
    
    # STEP 1: Create/clear the models/current/ directory
    MODEL_DIR = os.path.join(MODELS_FOLDER, 'current')
    # If old model exists, delete it
    if os.path.exists(MODEL_DIR):
        shutil.rmtree(MODEL_DIR)
    os.makedirs(MODEL_DIR, exist_ok=True)
    
    # STEP 2: Save classifier (trained Random Forest)
    CLASSIFIER_PATH = os.path.join(MODEL_DIR, 'classifier.pkl')
    classifier.save(CLASSIFIER_PATH)
    # OUTPUT: models/current/classifier.pkl (binary file, ~2-5 MB)
    
    # STEP 3: Save preprocessor (fitted StandardScaler)
    SCALER_PATH = os.path.join(MODEL_DIR, 'scaler.pkl')
    preprocessor.save(SCALER_PATH)
    # OUTPUT: models/current/scaler.pkl (binary file, ~1-2 KB)
    
    # STEP 4: Save metadata (JSON with info about the model)
    META_PATH = os.path.join(MODEL_DIR, 'metadata.json')
    meta = {
        'name': 'benfet_model',
        'created_at': '2026-04-05T12:34:56.789012',  # ISO timestamp
        'class_labels': ['cryptominer', 'ddos_bot', 'email_client', ...],
        'is_trained': True,
        'train_accuracy': 0.9847,              # Training accuracy
        'cv_mean_accuracy': 0.9760,            # Cross-validation accuracy
        'n_samples_used': 1600,                # Training set size
        'n_classes': 8,
    }
    if metadata:
        meta.update(metadata)
    
    with open(META_PATH, 'w') as f:
        json.dump(meta, f, indent=2)
    # OUTPUT: models/current/metadata.json (human-readable JSON)
    
    return MODEL_DIR
```

### Step 6.2: File Structure After Saving

```
models/
└── current/
    ├── classifier.pkl      ← The trained Random Forest (~ 3 MB binary)
    ├── scaler.pkl          ← The fitted StandardScaler (~ 800 B binary)
    └── metadata.json       ← Training info (human-readable)

METADATA.JSON EXAMPLE:
{
  "name": "benfet_model",
  "created_at": "2026-04-05T12:34:56.789012",
  "class_labels": [
    "cryptominer",
    "database_sync",
    "ddos_bot",
    "email_client",
    "file_transfer",
    "gaming",
    "malware_c2",
    "video_streamer",
    "vpn_user",
    "web_browser"
  ],
  "is_trained": true,
  "train_accuracy": 0.9847,
  "cv_mean_accuracy": 0.9760,
  "cv_std": 0.0095,
  "n_samples": 1600,
  "n_classes": 10
}
```

---

## Part 7: Training Endpoint (`app.py`)

### Step 7.1: Flask Route - Train Model

**File:** `app.py`, Line 491-520

```python
@app.route('/api/train', methods=['POST'])
def train_model():
    """
    HTTP Endpoint to trigger model training.
    
    REQUEST:
      POST /api/train
      {
        "n_samples_per_profile": 200,
        "model_name": "v2_improved"  (optional)
      }
    
    RESPONSE:
      {
        "status": "trained",
        "metrics": {
          "train_accuracy": 0.9847,
          "cv_mean_accuracy": 0.9760,
          "cv_std": 0.0095,
          "n_samples": 1600,
          "n_classes": 8,
          "class_labels": [...]
        },
        "model_path": "/path/to/models/current",
        "dataset_size": 1600
      }
    """
    try:
        # Extract request parameters
        data = request.get_json(silent=True) or {}
        n_samples = data.get('n_samples_per_profile', 200)
        model_name = data.get('model_name', None)
        
        print("[TRAIN] Starting model training...")
        
        # ─── STEP 1: Generate Synthetic Dataset ─────────────────────────
        print(f"[TRAIN] Generating dataset (200 samples per profile)...")
        df = generate_dataset(n_samples_per_profile=n_samples)
        # Result: DataFrame with 1600 rows, 78 features + 1 label
        print(f"[TRAIN] Dataset created: {len(df)} samples, {len(df.columns)} columns")
        # Example output:
        #   Dataset created: 1600 samples, 79 columns
        
        # ─── STEP 2: Preprocess Features ─────────────────────────────────
        print("[TRAIN] Preprocessing features (scaling)...")
        preprocessor = Preprocessor()
        X, y = preprocessor.fit_transform(df)
        # X shape: (1600, 78) - scaled features
        # y shape: (1600,) - labels
        print(f"[TRAIN] Features preprocessed: X shape={X.shape}, y shape={y.shape}")
        # Example output:
        #   Features preprocessed: X shape=(1600, 78), y shape=(1600,)
        
        # ─── STEP 3: Train Classifier ───────────────────────────────────
        print("[TRAIN] Training Random Forest classifier...")
        classifier = BehavioralClassifier()
        metrics = classifier.train(X, y)
        # Trains 100-tree ensemble
        # Computes cross-validation metrics
        print(f"[TRAIN] Training complete!")
        print(f"  - Training Accuracy: {metrics['train_accuracy']:.2%}")
        print(f"  - CV Mean Accuracy: {metrics['cv_mean_accuracy']:.2%}")
        print(f"  - Classes: {len(metrics['class_labels'])}")
        # Example output:
        #   Training complete!
        #   - Training Accuracy: 98.47%
        #   - CV Mean Accuracy: 97.60%
        #   - Classes: 8
        
        # ─── STEP 4: Save Models ────────────────────────────────────────
        print("[TRAIN] Saving models to disk...")
        model_dir = save_model(classifier, preprocessor, name=model_name, metadata=metrics)
        print(f"[TRAIN] Models saved to: {model_dir}")
        # Files created:
        #   - models/current/classifier.pkl (~ 3 MB)
        #   - models/current/scaler.pkl (~ 800 B)
        #   - models/current/metadata.json
        
        # Return success response
        return jsonify({
            'status': 'trained',
            'metrics': metrics,
            'model_path': model_dir,
            'dataset_size': len(df),
        }), 200
    
    except Exception as e:
        print(f"[ERROR] Training failed: {str(e)}")
        import traceback
        print(traceback.format_exc())
        return jsonify({'error': str(e), 'traceback': traceback.format_exc()}), 500
```

---

## Part 8: Complete Training Flow Diagram

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                        COMPLETE TRAINING FLOW                               │
└─────────────────────────────────────────────────────────────────────────────┘

USER ACTION: Click "Train Model" button in Web UI
                             │
                             ▼
            POST /api/train (with parameters)
                             │
                    ┌────────┴─────────┐
                    │   app.py line    │
                    │   491-520        │
                    └────────┬─────────┘
                             │
                             ▼
       ┌──────────────────────────────────────────┐
       │  STEP 1: Generate Synthetic Dataset      │
       │─────────────────────────────────────────┤
       │  • Call dataset_generator.py             │
       │  • For each of 8 profiles:               │
       │    - Generate 200 random samples         │
       │    - Each sample has 78 behavioral       │
       │      features sampled from profile       │
       │      parameter ranges                    │
       │                                           │
       │  OUTPUT: DataFrame(1600 rows, 79 cols)   │
       │  Columns: [feature_1, ..., feature_78,   │
       │            label]                        │
       └──────────┬───────────────────────────────┘
                  │
                  ▼
       ┌──────────────────────────────────────────┐
       │  STEP 2: Preprocess Features             │
       │─────────────────────────────────────────┤
       │  • Create Preprocessor() object          │
       │  • Call fit_transform(DataFrame)         │
       │    - Clean missing/infinite values       │
       │    - Fit StandardScaler on 78 features   │
       │      (compute mean and std per feature)  │
       │    - Apply scaling to 1600 samples       │
       │                                           │
       │  OUTPUT:                                 │
       │  • X: (1600, 78) scaled features        │
       │  • y: (1600,) labels                    │
       │  • Stored: Preprocessor object with      │
       │    fitted scaler (mean/std parameters)   │
       └──────────┬───────────────────────────────┘
                  │
                  ▼
       ┌──────────────────────────────────────────┐
       │  STEP 3: Train Classifier                │
       │─────────────────────────────────────────┤
       │  • Create BehavioralClassifier() object  │
       │  • Call train(X, y)                      │
       │    - Train Random Forest (100 trees)     │
       │    - Each tree sees random subset of     │
       │      data (1600 samples) and features    │
       │    - Compute training accuracy: 98.47%   │
       │    - 5-fold cross-validation: 97.60%     │
       │                                           │
       │  OUTPUT: Trained RandomForest object     │
       │  with feature importances               │
       └──────────┬───────────────────────────────┘
                  │
                  ▼
       ┌──────────────────────────────────────────┐
       │  STEP 4: Save Models                     │
       │─────────────────────────────────────────┤
       │  • Call model_manager.save_model()       │
       │                                           │
       │  • Pickle classifier object              │
       │    → models/current/classifier.pkl       │
       │    (binary file ~3 MB)                   │
       │                                           │
       │  • Pickle preprocessor.scaler            │
       │    → models/current/scaler.pkl           │
       │    (binary file ~800 B)                 │
       │                                           │
       │  • Save metadata as JSON                 │
       │    → models/current/metadata.json        │
       │    (human-readable)                      │
       │                                           │
       │  OUTPUT FILES:                           │
       │  ✓ classifier.pkl (trained model)       │
       │  ✓ scaler.pkl (fitted scaler)           │
       │  ✓ metadata.json (training info)        │
       └──────────┬───────────────────────────────┘
                  │
                  ▼
         Flask returns: {
           "status": "trained",
           "metrics": {
             "train_accuracy": 0.9847,
             "cv_mean_accuracy": 0.9760,
             ...
           },
           "model_path": "models/current",
           "dataset_size": 1600
         }
                  │
                  ▼
      Web UI displays: "✅ Model trained successfully!"
                    Accuracy: 98.47% | CV: 97.60%
```

---

## Part 9: Inference - Using the Saved Models

### Step 9.1: Loading Models

**File:** `app.py`, Line 421-450

```python
@app.route('/api/predict/<analysis_id>', methods=['GET'])
def predict(analysis_id):
    """Use the saved classifier.pkl and scaler.pkl to make predictions."""
    
    # Extract analysis record
    record = get_analysis(analysis_id)
    features_df = pd.DataFrame(record['features'])
    
    # ─── LOAD SAVED MODELS ──────────────────────────────
    print(f"[PREDICT] Loading model...")
    classifier, preprocessor, model_meta = load_model()
    # ↓ This loads:
    #   - classifier.pkl → RestoreRandomForest object
    #   - scaler.pkl → Restore StandardScaler with saved mean/std
    #   - metadata.json → Training info
    
    # ─── NORMALIZE NEW FEATURES ─────────────────────────
    print(f"[PREDICT] Transforming features...")
    X = preprocessor.transform(features_df)
    # Uses the FITTED scaler (mean/std from training)
    # NOT refitted on new data (prevents data leakage)
    
    # ─── MAKE PREDICTIONS ───────────────────────────────
    print(f"[PREDICT] Running model predictions...")
    results = classifier.predict_with_details(X)
    # Feed X through the 100 decision trees
    # Aggregate predictions → final label & confidence
    
    # Example result:
    # {
    #   "prediction": "web_browser",
    #   "confidence": 0.9621,
    #   "probabilities": {
    #     "web_browser": 0.9621,
    #     "email_client": 0.0245,
    #     "video_streamer": 0.0089,
    #     ...
    #   }
    # }
    
    return jsonify({
        'analysis_id': analysis_id,
        'status': 'predicted',
        'predictions': results,
    })
```

### Step 9.2: Pickle - How Models Are Stored

```
PICKLE FORMAT:
===============

classifier.pkl is a serialized Python object containing:
  └── RandomForestClassifier object
      ├── 100 Decision Trees (binary structures)
      ├── Feature importances
      ├── Class labels: ['web_browser', 'malware_c2', ...]
      ├── Random state
      └── Hyperparameters (n_estimators=100, etc.)

scaler.pkl is a serialized Python object containing:
  └── StandardScaler object
      ├── mean: array([0.234, 0.156, ..., 0.456])  (78 values)
      ├── scale_: array([1.234, 0.876, ..., 1.456]) (78 values)
      ├── var_: array([...]) (variance per feature)
      └── n_samples_seen: 1600

When you call pickle.load(file):
  1. Reads binary serialized data
  2. Reconstructs exact Python objects in memory
  3. Objects are ready to use (predict, transform, etc.)
```

---

## Part 10: Feature Columns - The 78 Features Used

**File:** `ml/preprocessor.py`, Line 29-90

```python
FEATURE_COLUMNS = [
    # ═══ 1. TEMPORAL FEATURES (21 features) ═════════════════════════
    #       Time-based characteristics of the network flow
    'flow_duration',           # Total duration (seconds)
    'iat_mean', 'iat_std', 'iat_min', 'iat_max',    # Inter-arrival times
    'fwd_iat_mean', 'fwd_iat_std', 'fwd_iat_min', 'fwd_iat_max',  # Forward IAT
    'bwd_iat_mean', 'bwd_iat_std', 'bwd_iat_min', 'bwd_iat_max',  # Backward IAT
    'active_time_mean', 'active_time_std', 'active_time_min', 'active_time_max',
    'idle_time_mean', 'idle_time_std', 'idle_time_min', 'idle_time_max',

    # ═══ 2. SPATIAL FEATURES (24 features) ══════════════════════════
    #       Packet structure and size patterns
    'total_fwd_packets', 'total_bwd_packets',  # Packet counts
    'total_fwd_bytes', 'total_bwd_bytes',      # Byte counts
    'fwd_pkt_len_mean', 'fwd_pkt_len_std', 'fwd_pkt_len_min', 'fwd_pkt_len_max',
    'bwd_pkt_len_mean', 'bwd_pkt_len_std', 'bwd_pkt_len_min', 'bwd_pkt_len_max',
    'avg_packet_size', 'pkt_len_variance',
    'spl_1', 'spl_2', 'spl_3', 'spl_4', 'spl_5',   # Sequence of packet lengths
    'spl_6', 'spl_7', 'spl_8', 'spl_9', 'spl_10',  # (first 10 packets)

    # ═══ 3. VOLUMETRIC & DIRECTIONAL FEATURES (8 features) ══════════
    #       Traffic volume and directionality
    'flow_bytes_per_sec', 'flow_packets_per_sec',  # Throughput
    'down_up_ratio',                               # Download:Upload ratio
    'fwd_bwd_packet_ratio',                        # Forward:Backward ratio
    'burst_count', 'burst_avg_size', 'burst_avg_duration', 'burst_total_packets',

    # ═══ 4. TCP/IP FLAG FEATURES (14 features) ══════════════════════
    #       Protocol-level characteristics
    'init_win_fwd', 'init_win_bwd',           # TCP initial window size
    'fwd_header_len', 'bwd_header_len',       # IP/TCP header sizes
    'fin_flag_count', 'syn_flag_count', 'rst_flag_count',  # TCP flags
    'psh_flag_count', 'ack_flag_count', 'urg_flag_count',
    'ttl_mean', 'ttl_std',                    # Time-to-Live values
    'dns_query_count', 'total_packets',       # Protocol counts

    # ═══ 5. ENCRYPTED/TLS FEATURES (11 features) ═══════════════════
    #       HTTPS/TLS characteristics
    'tls_num_ciphersuites', 'tls_num_extensions',   # TLS options
    'tls_handshake_duration', 'tls_version',        # TLS protocol
    'tls_has_sni',                                   # SNI present
    'tls_ext_lengths_mean', 'tls_ext_lengths_std',  # Extension headers
    'tls_cipher_entropy', 'tls_is_resumed',         # TLS specifics
    'tls_has_ja3', 'tls_ja3_numeric',               # JA3 fingerprint
]

# Total: 78 features (21 + 24 + 8 + 14 + 11)
```

---

## Part 11: Complete Training Command Flow

### From Web UI Click to Pickle Files

```
USER INTERACTION:
┌─────────────────────────────────────────────────────┐
│ static/index.html (Web UI)                          │
│                                                     │
│  User clicks: [🧠 Train Model]                      │
│                                                     │
│  JavaScript triggers:                               │
│    fetch('/api/train', {method: 'POST'})            │
└──────────────┬──────────────────────────────────────┘
               │
               ▼
┌──────────────────────────────────────────────────────┐
│ app.py: @app.route('/api/train', methods=['POST'])  │
│ (Line 491)                                           │
└──────────┬───────────────────────────────────────────┘
           │
           ├─→ from ml.dataset_generator import generate_dataset
           │   └─→ dataset_generator.py: generate_dataset()
           │       └─→ 8 profiles × 200 samples = 1600 rows
           │
           ├─→ from ml.preprocessor import Preprocessor
           │   └─→ preprocessor.py: preprocessor.fit_transform(df)
           │       └─→ StandardScaler.fit_transform(X, y)
           │
           ├─→ from ml.classifier import BehavioralClassifier
           │   └─→ classifier.py: classifier.train(X, y)
           │       └─→ RandomForestClassifier.fit(X, y)
           │
           └─→ from ml.model_manager import save_model
               └─→ model_manager.py: save_model(classifier, preprocessor, metadata)
                   │
                   ├─→ classifier.save('models/current/classifier.pkl')
                   │   └─→ pickle.dump(self.model, file)
                   │       └─→ Binary file: RandomForest object serialized
                   │           OUTPUT: classifier.pkl (~3 MB)
                   │
                   ├─→ preprocessor.save('models/current/scaler.pkl')
                   │   └─→ pickle.dump(self.scaler, file)
                   │       └─→ Binary file: StandardScaler object serialized
                   │           OUTPUT: scaler.pkl (~800 B)
                   │
                   └─→ Save metadata.json
                       └─→ JSON with training stats
                           OUTPUT: metadata.json

FINAL OUTPUT FILES:
┌──────────────────────────────────────────────────┐
│ models/current/                                  │
│ ├── classifier.pkl   (3 MB, binary)             │
│ ├── scaler.pkl       (800 B, binary)            │
│ └── metadata.json    (2 KB, human-readable)     │
└──────────────────────────────────────────────────┘
```

---

## Summary Table

| Component | Purpose | Input | Output | File |
|-----------|---------|-------|--------|------|
| **Dataset Generator** | Create 1600 synthetic samples | 8 behavioral profiles | DataFrame(1600, 79) | `dataset_generator.py` |
| **Preprocessor** | Normalize 78 features | Raw DataFrame | X(1600, 78) standardized | `preprocessor.py` |
| **Classifier** | Train Random Forest | X(1600, 78), y(1600) | 100-tree model, accuracies | `classifier.py` |
| **Model Manager** | Serialize models to disk | Classifier + Preprocessor | classifier.pkl + scaler.pkl | `model_manager.py` |
| **Inference** | Make predictions on new data | test_features(n, 78) | predictions + confidence | `app.py` /api/predict |

---

## Key Concepts

### 1. **No IP-Based Training**
The classifier is trained on pure **behavioral features** - NOT IP addresses, port numbers, or any network identifiers. This makes it robust to:
- VPN usage
- IP address changes
- Network transitions (WiFi ↔ Mobile)

### 2. **Synthetic Data**
All training data is **generated** from profile ranges, NOT collected from real traffic. This:
- Allows rapid iteration
- Ensures balanced classes (200 per profile)
- Protects privacy
- Is reproducible (fixed random_state)

### 3. **Feature Scaling**
StandardScaler is **fitted on training data only**, then applied to test data:
- **Training**: `scaler.fit_transform(training_data)`
- **Inference**: `scaler.transform(test_data)` (using training mean/std)
- This prevents **data leakage** (model wouldn't learn proper normalization for real deployment data)

### 4. **Random Forest Ensemble**
100 trees vote on predictions:
- Each tree gets random subset of data + features
- Robustness to overfitting
- Feature importance rankings
- Confidence scores (probability distributions)

### 5. **Pickle Serialization**
Models are saved as binary pickled objects:
- ✅ Preserves all Python object state
- ✅ Fast loading (microseconds)
- ⚠️ Only works with Python (not cross-language)
- ⚠️ Version-sensitive (scikit-learn versions must match)

