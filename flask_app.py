from flask import Flask, request, jsonify

from flask_cors import CORS

# Initialize Flask app and enable CORS
app = Flask(__name__)
CORS(app)


@app.route('/webhook', methods=['POST'])
def fromStript():
    payload = request.data
    headers = request.headers

    print("Headers:", headers)
    print("Raw payload:", payload)

    # If JSON body is needed
    try:
        json_data = request.get_json()
        print("JSON data:", json_data)
    except Exception as e:
        print("Error parsing JSON:", str(e))

    return jsonify({'status': 'received'}), 200



#if __name__ == '__main__':
# Run the Flask development server (for production, use a WSGI server like gunicorn)
#app.run(host='0.0.0.0', port=8000, debug=True)
