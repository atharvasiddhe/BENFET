"""
BENFET - Flask Backend Application (v3)
Main entry point for the Behavioral Fingerprinting for Network Forensics system.
Features: PCAP upload, live capture, 78-feature analysis, behavioral predictions,
PDF report generation, and IP-change resilience demonstration.
"""

import os
import sys
import json
import uuid
import traceback
from datetime import datetime
from flask import Flask, request, jsonify, send_from_directory, send_file

# Ensure project root is in path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
from config import UPLOAD_FOLDER, MODELS_FOLDER, REPORTS_FOLDER, ANALYSIS_FOLDER, ALLOWED_EXTENSIONS

app = Flask(__name__, static_folder='static', static_url_path='/static')
app.config['MAX_CONTENT_LENGTH'] = config.MAX_CONTENT_LENGTH

# Add CORS headers to all responses
@app.after_request
def add_cors_headers(response):
    response.headers['Access-Control-Allow-Origin'] = '*'
    response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
    return response

# In-memory storage for analysis results (keyed by analysis_id)
analysis_cache = {}

# Warm-populate cache from disk on startup so the server is consistent
# after a restart even if in-flight writes finished before the crash.
def _load_cache_from_disk():
    if not os.path.exists(ANALYSIS_FOLDER):
        return
    for fname in os.listdir(ANALYSIS_FOLDER):
        if fname.endswith('.json'):
            aid = fname[:-5]
            fpath = os.path.join(ANALYSIS_FOLDER, fname)
            try:
                with open(fpath, 'r') as f:
                    analysis_cache[aid] = json.load(f)
            except (json.JSONDecodeError, OSError):
                pass  # Corrupt/partial file — skip; will be reanalysed on demand

_load_cache_from_disk()


# ─── Helpers ────────────────────────────────────────────────────────────────

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def get_analysis(analysis_id):
    if analysis_id in analysis_cache:
        return analysis_cache[analysis_id]
    cache_path = os.path.join(ANALYSIS_FOLDER, f"{analysis_id}.json")
    if os.path.exists(cache_path):
        with open(cache_path, 'r') as f:
            data = json.load(f)
        analysis_cache[analysis_id] = data
        return data
    return None


def save_analysis(analysis_id, data):
    analysis_cache[analysis_id] = data
    cache_path = os.path.join(ANALYSIS_FOLDER, f"{analysis_id}.json")
    with open(cache_path, 'w') as f:
        json.dump(data, f, default=str)


def _valid_analysis_id(analysis_id):
    """Guard against path traversal: allow only hex IDs of 6–16 chars."""
    import re
    return bool(re.match(r'^[a-f0-9]{6,16}$', analysis_id))


# ─── Static / Frontend ─────────────────────────────────────────────────────

@app.route('/')
def index():
    return send_from_directory('static', 'index.html')


# ═══════════════════════════════════════════════════════════════════════════
#  API: PCAP Upload
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/api/upload', methods=['POST'])
def upload_pcap():
    """Upload a PCAP file for analysis."""
    if 'file' not in request.files:
        return jsonify({'error': 'No file part in the request'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400

    if not allowed_file(file.filename):
        return jsonify({'error': f'Invalid file type. Allowed: {", ".join(ALLOWED_EXTENSIONS)}'}), 400

    analysis_id = str(uuid.uuid4())[:8]
    filename = f"{analysis_id}_{file.filename}"
    filepath = os.path.join(UPLOAD_FOLDER, filename)
    
    try:
        print(f"[UPLOAD] Uploading: {filename}")
        file.save(filepath)
        file_size = os.path.getsize(filepath)
        print(f"[UPLOAD] File saved to: {filepath} (size: {file_size} bytes)")
        
        save_analysis(analysis_id, {
            'id': analysis_id,
            'filename': file.filename,
            'filepath': filepath,
            'status': 'uploaded',
            'source': 'upload',
            'uploaded_at': datetime.now().isoformat(),
        })
        print(f"[UPLOAD] Analysis record created: {analysis_id}")

        return jsonify({
            'analysis_id': analysis_id,
            'filename': file.filename,
            'status': 'uploaded',
            'message': 'File uploaded. Use /api/analyze/<id> to run analysis.',
        })
    except Exception as e:
        print(f"[ERROR] Upload failed: {str(e)}")
        import traceback
        print(traceback.format_exc())
        return jsonify({'error': f'Upload failed: {str(e)}'}), 500


# ═══════════════════════════════════════════════════════════════════════════
#  API: Live Packet Capture
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/api/capture/interfaces', methods=['GET'])
def list_interfaces():
    """List available network interfaces for live capture."""
    from core.live_capture import get_interfaces
    return jsonify({'interfaces': get_interfaces()})


@app.route('/api/capture/start', methods=['POST'])
def start_capture():
    """Start a live packet capture session."""
    from core.live_capture import start_capture as _start

    data = request.get_json(silent=True) or {}
    result = _start(
        interface=data.get('interface'),
        duration=data.get('duration', 60),
        packet_count=data.get('packet_count', 10000),
    )

    return jsonify(result)


@app.route('/api/capture/stop', methods=['POST'])
def stop_capture():
    """Stop the active capture session and create an analysis entry."""
    from core.live_capture import stop_capture as _stop

    result = _stop()

    # If capture produced a file, create analysis entry
    if result.get('output_file') and os.path.exists(result.get('output_file', '')):
        analysis_id = str(uuid.uuid4())[:8]
        filename = os.path.basename(result['output_file'])

        save_analysis(analysis_id, {
            'id': analysis_id,
            'filename': filename,
            'filepath': result['output_file'],
            'status': 'uploaded',
            'source': 'live_capture',
            'packets_captured': result['packets_captured'],
            'capture_duration': result['duration'],
            'uploaded_at': datetime.now().isoformat(),
        })

        result['analysis_id'] = analysis_id
        result['message'] = f'Capture saved. Use /api/analyze/{analysis_id} to run analysis.'

    return jsonify(result)


@app.route('/api/capture/status', methods=['GET'])
def capture_status():
    """Get the current capture status."""
    from core.live_capture import get_capture_status
    return jsonify(get_capture_status())


# ═══════════════════════════════════════════════════════════════════════════
#  API: Run Analysis
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/api/analyze/<analysis_id>', methods=['GET'])
def run_analysis(analysis_id):
    """Run the full analysis pipeline on an uploaded or captured PCAP."""
    if not _valid_analysis_id(analysis_id):
        return jsonify({'error': 'Invalid analysis ID'}), 400
    record = get_analysis(analysis_id)
    if not record:
        return jsonify({'error': 'Analysis not found'}), 404

    try:
        from core.pcap_parser import parse_pcap
        from core.feature_extractor import extract_features
        from core.flow_analyzer import analyze_flows
        from core.topology_mapper import build_topology

        filepath = record['filepath']
        if not os.path.exists(filepath):
            raise FileNotFoundError(f"PCAP file not found: {filepath}")

        print(f"[ANALYSIS] Starting analysis for {analysis_id}: {filepath}")
        parsed = parse_pcap(filepath)
        print(f"[ANALYSIS] Parsed PCAP: {parsed['metadata']['total_packets']} packets, {parsed['metadata']['total_flows']} flows")
        
        if parsed['metadata']['total_packets'] == 0 or parsed['metadata']['total_flows'] == 0:
            raise ValueError('No packets/flows found in PCAP file. Ensure the capture file is valid.')

        print(f"[ANALYSIS] Extracting features...")
        features_df = extract_features(parsed)
        print(f"[ANALYSIS] Extracted {len(features_df)} feature vectors")
        
        flow_analysis = analyze_flows(parsed)
        topology = build_topology(parsed)

        record.update({
            'status': 'analyzed',
            'metadata': parsed['metadata'],
            'flow_analysis': flow_analysis,
            'topology': topology,
            'features': features_df.to_dict(orient='records') if not features_df.empty else [],
            'analyzed_at': datetime.now().isoformat(),
        })
        save_analysis(analysis_id, record)
        print(f"[ANALYSIS] Analysis complete for {analysis_id}")

        return jsonify({
            'analysis_id': analysis_id,
            'status': 'analyzed',
            'metadata': parsed['metadata'],
            'total_flows': len(features_df),
            'protocol_distribution': flow_analysis.get('protocol_distribution', []),
            'topology_stats': topology.get('stats', {}),
        })

    except Exception as e:
        print(f"[ERROR] Analysis failed for {analysis_id}: {str(e)}")
        import traceback as tb
        print(tb.format_exc())
        return jsonify({'error': str(e), 'traceback': traceback.format_exc()}), 500


# ═══════════════════════════════════════════════════════════════════════════
#  API: Topology
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/api/topology/<analysis_id>', methods=['GET'])
def get_topology(analysis_id):
    """Get network topology graph data for visualization."""
    if not _valid_analysis_id(analysis_id):
        return jsonify({'error': 'Invalid analysis ID'}), 400
    record = get_analysis(analysis_id)
    if not record:
        return jsonify({'error': 'Analysis not found'}), 404
    if 'topology' not in record:
        return jsonify({'error': 'Analysis not yet run.'}), 400
    return jsonify(record['topology'])


# ═══════════════════════════════════════════════════════════════════════════
#  API: Predict / Fingerprint
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/api/predict/<analysis_id>', methods=['GET'])
def predict(analysis_id):
    """Run behavioral fingerprinting predictions."""
    if not _valid_analysis_id(analysis_id):
        return jsonify({'error': 'Invalid analysis ID'}), 400
    record = get_analysis(analysis_id)
    if not record:
        return jsonify({'error': 'Analysis not found'}), 404
    if not record.get('features'):
        return jsonify({'error': 'No features extracted. Run /api/analyze/<id> first.'}), 400

    try:
        import pandas as pd
        from ml.model_manager import load_model
        
        print(f"[PREDICT] Starting prediction for {analysis_id}")
        print(f"[PREDICT] Loading model...")
        classifier, preprocessor, model_meta = load_model()
        
        print(f"[PREDICT] Creating feature dataframe ({len(record['features'])} features)...")
        features_df = pd.DataFrame(record['features'])
        
        # Check if features have the right columns
        if features_df.empty:
            return jsonify({'error': 'No feature data available'}), 400
        
        print(f"[PREDICT] Transforming features...")
        X = preprocessor.transform(features_df)
        
        print(f"[PREDICT] Running model predictions...")
        results = classifier.predict_with_details(X)
        
        print(f"[PREDICT] Generating explanations...")
        try:
            from xai.explainer import explain_batch
            explanations = explain_batch(classifier, X)
        except (ImportError, ModuleNotFoundError) as e:
            print(f"[WARNING] XAI module not available: {str(e)}")
            # Fallback: generate simple explanations without XAI
            explanations = [
                {
                    'prediction': r.get('prediction', 'unknown'),
                    'confidence': r.get('confidence', 0),
                    'top_features': [],
                    'explanation_text': f"{r.get('prediction', 'unknown')} ({round(r.get('confidence', 0)*100, 1)}%)"
                }
                for r in results
            ]

        record['predictions'] = results
        record['explanations'] = [
            {
                'prediction': e.get('prediction', 'unknown'),
                'confidence': e.get('confidence', 0),
                'top_features': e.get('top_features', []),
                'explanation_text': e.get('explanation_text', str(e)),
            }
            for e in explanations
        ]
        record['status'] = 'predicted'
        save_analysis(analysis_id, record)
        print(f"[PREDICT] Prediction complete for {analysis_id}")

        return jsonify({
            'analysis_id': analysis_id,
            'status': 'predicted',
            'predictions': results,
            'explanations': record['explanations'],
        })

    except FileNotFoundError:
        print(f"[ERROR] Model not found for {analysis_id}")
        return jsonify({'error': 'No trained model found. Click "🧠 Train Model" first.'}), 400
    except Exception as e:
        print(f"[ERROR] Prediction failed for {analysis_id}: {str(e)}")
        import traceback as tb
        print(tb.format_exc())
        return jsonify({'error': str(e), 'traceback': traceback.format_exc()}), 500


# ═══════════════════════════════════════════════════════════════════════════
#  API: Generate PDF Report
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/api/report/<analysis_id>', methods=['GET'])
def generate_report(analysis_id):
    """Generate and download a PDF forensic report."""
    if not _valid_analysis_id(analysis_id):
        return jsonify({'error': 'Invalid analysis ID'}), 400
    record = get_analysis(analysis_id)
    if not record:
        return jsonify({'error': 'Analysis not found'}), 404

    try:
        from reports.pdf_report import generate_pdf_report

        report_path = generate_pdf_report(
            analysis_id=analysis_id,
            analysis_data=record.get('flow_analysis', {}),
            predictions=record.get('predictions', []),
            explanations=record.get('explanations', []),
            topology=record.get('topology', {}),
            metadata=record.get('metadata', {}),
        )

        return send_file(
            report_path,
            mimetype='application/pdf',
            as_attachment=True,
            download_name=f'BENFET_Report_{analysis_id}.pdf',
        )

    except Exception as e:
        return jsonify({'error': str(e), 'traceback': traceback.format_exc()}), 500


# ═══════════════════════════════════════════════════════════════════════════
#  API: Train Model
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/api/train', methods=['POST'])
def train_model():
    """Train a new behavioral fingerprinting model."""
    try:
        from ml.dataset_generator import generate_dataset
        from ml.preprocessor import Preprocessor
        from ml.classifier import BehavioralClassifier
        from ml.model_manager import save_model

        data = request.get_json(silent=True) or {}
        n_samples = data.get('n_samples_per_profile', 200)
        model_name = data.get('model_name', None)

        df = generate_dataset(n_samples_per_profile=n_samples)
        preprocessor = Preprocessor()
        X, y = preprocessor.fit_transform(df)

        classifier = BehavioralClassifier()
        metrics = classifier.train(X, y)

        model_dir = save_model(classifier, preprocessor, name=model_name, metadata=metrics)

        return jsonify({
            'status': 'trained',
            'metrics': metrics,
            'model_path': model_dir,
            'dataset_size': len(df),
        })

    except Exception as e:
        return jsonify({'error': str(e), 'traceback': traceback.format_exc()}), 500


# ═══════════════════════════════════════════════════════════════════════════
#  API: Model Info (Single model)
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/api/models', methods=['GET'])
def list_models():
    """Get info about the current trained model."""
    from ml.model_manager import model_exists, get_model_info
    info = get_model_info()
    return jsonify({
        'model_exists': model_exists(),
        'model': info,
    })


# ═══════════════════════════════════════════════════════════════════════════
#  API: Flow Details
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/api/flows/<analysis_id>', methods=['GET'])
def get_flows(analysis_id):
    """Get detailed flow data."""
    if not _valid_analysis_id(analysis_id):
        return jsonify({'error': 'Invalid analysis ID'}), 400
    record = get_analysis(analysis_id)
    if not record:
        return jsonify({'error': 'Analysis not found'}), 404

    return jsonify({
        'analysis_id': analysis_id,
        'flow_analysis': record.get('flow_analysis', {}),
        'features': record.get('features', []),
    })


# ═══════════════════════════════════════════════════════════════════════════
#  API: Dashboard Summary
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/api/summary', methods=['GET'])
def dashboard_summary():
    """Get system state for the dashboard."""
    from ml.model_manager import model_exists, get_model_info

    analyses = []
    if os.path.exists(ANALYSIS_FOLDER):
        for f in os.listdir(ANALYSIS_FOLDER):
            if f.endswith('.json'):
                try:
                    with open(os.path.join(ANALYSIS_FOLDER, f), 'r') as fh:
                        data = json.load(fh)
                    analyses.append({
                        'id': data.get('id', f.replace('.json', '')),
                        'filename': data.get('filename', 'unknown'),
                        'status': data.get('status', 'unknown'),
                        'source': data.get('source', 'upload'),
                        'uploaded_at': data.get('uploaded_at', ''),
                    })
                except Exception:
                    pass

    model_info = get_model_info()
    from ml.dataset_generator import USER_PROFILES
    return jsonify({
        'total_analyses': len(analyses),
        'total_profiles': len(USER_PROFILES),  # Behavioral profiles (malware_c2, normal_browsing, etc.) dynamically counted
        'total_features': 78,  # Total features extracted per flow
        'analyses': sorted(analyses, key=lambda x: x.get('uploaded_at', ''), reverse=True),
        'model_exists': model_exists(),
        'model': model_info,
    })


# ═══════════════════════════════════════════════════════════════════════════
#  API: Behavioral Consistency Report
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/api/behavioral-consistency', methods=['GET'])
def behavioral_consistency():
    """
    Analyze behavioral consistency across all analyzed sessions.
    Shows how flows with different IPs can share the same behavioral profile,
    demonstrating that behavioral fingerprinting persists across IP changes.
    """
    consistency_data = {
        'message': (
            'Behavioral fingerprinting identifies devices by their traffic patterns — '
            'not by IP address. Even when a suspect uses a VPN or changes their IP, '
            'the behavioral fingerprint (timing patterns, packet sizes, burst behavior, '
            'TCP characteristics, TLS metadata) remains consistent.'
        ),
        'feature_categories': [
            {'name': 'Temporal', 'count': 21, 'desc': 'Flow duration, forward/backward IAT stats, active/idle time', 'icon': '⏱️'},
            {'name': 'Spatial', 'count': 24, 'desc': 'Directional packet sizes, sequence of packet lengths, variance', 'icon': '📐'},
            {'name': 'Volumetric', 'count': 8, 'desc': 'Transfer rates, upload/download ratio, burst patterns', 'icon': '📊'},
            {'name': 'TCP/IP Flags', 'count': 14, 'desc': 'Initial window sizes, header lengths, all 6 TCP flag counts, TTL', 'icon': '🔧'},
            {'name': 'TLS/Encrypted', 'count': 11, 'desc': 'JA3 hash, ciphersuite count/entropy, handshake duration', 'icon': '🔐'}
        ],
        'total_features': 78,
        'ip_dependent_features': 0,
        'behavior_dependent_features': 78,
    }

    # Find all analyzed sessions and group predictions by profile
    profiles_seen = {}
    if os.path.exists(ANALYSIS_FOLDER):
        for f in os.listdir(ANALYSIS_FOLDER):
            if f.endswith('.json'):
                try:
                    with open(os.path.join(ANALYSIS_FOLDER, f), 'r') as fh:
                        data = json.load(fh)
                    preds = data.get('predictions', [])
                    features = data.get('features', [])
                    for i, pred in enumerate(preds):
                        label = pred.get('prediction', 'unknown')
                        if label not in profiles_seen:
                            profiles_seen[label] = []
                        entry = {
                            'analysis_id': data.get('id', '?'),
                            'confidence': pred.get('confidence', 0),
                        }
                        if i < len(features):
                            entry['src_ip'] = features[i].get('src_ip', '?')
                            entry['dst_ip'] = features[i].get('dst_ip', '?')
                        profiles_seen[label].append(entry)
                except Exception:
                    pass

    # Build consistency summary
    consistency_data['profiles'] = {}
    for label, entries in profiles_seen.items():
        unique_ips = set()
        for e in entries:
            unique_ips.add(e.get('src_ip', '?'))
        consistency_data['profiles'][label] = {
            'total_matches': len(entries),
            'unique_source_ips': list(unique_ips),
            'ip_count': len(unique_ips),
            'avg_confidence': round(
                sum(e['confidence'] for e in entries) / len(entries) * 100, 1
            ) if entries else 0,
            'ip_change_resilient': len(unique_ips) > 1,
        }

    return jsonify(consistency_data)


# ═══════════════════════════════════════════════════════════════════════════
#  Run Server
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == '__main__':
    # Ensure application runs as Administrator on Windows for proper Npcap access
    # (Disabled for testing - can be re-enabled if needed)
    
    # def is_admin():
    #     """Check admin privileges. Returns True on non-Windows platforms."""
    #     if os.name == 'nt':
    #         try:
    #             import ctypes
    #             return ctypes.windll.shell32.IsUserAnAdmin()
    #         except Exception:
    #             return False
    #     return True  # Linux/Mac: assume sufficient privileges

    # if os.name == 'nt' and not is_admin():
    #     print("[WARNING] Not running as Administrator. Requesting elevation for Npcap live capture...")
    #     import ctypes
    #     ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, " ".join([os.path.abspath(__file__)] + sys.argv[1:]), None, 1)
    #     sys.exit()

    print("[OK] Starting BENFET Flask application...")
    print("\n" + "="*60)
    print("   BENFET v3 — Behavioral Fingerprinting for Network")
    print("   Forensics in Encrypted Traffic")
    print("   78 Features | Live Capture | PDF Reports")
    print("="*60 + "\n")
    app.run()

