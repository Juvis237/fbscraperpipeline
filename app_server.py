from flask import Flask, request, jsonify
from flask_cors import CORS
import uuid
import requests
from urllib.parse import urlparse
import os
from firebase_utils import upload_image_to_firebase
import logging

# Initialize Flask app and enable CORS
app = Flask(__name__)
CORS(app)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@app.route('/debug/routes', methods=['GET'])
def debug_routes():
    routes = []
    for rule in app.url_map.iter_rules():
        routes.append({
            'rule': rule.rule,
            'endpoint': rule.endpoint,
            'methods': list(rule.methods)
        })
    return jsonify({'routes': routes})


@app.route('/', methods=['GET'])
def root():
    return jsonify({
        'status': 'healthy',
        'message': 'Facebook Marketplace Image Refresher API is running',
        'version': '1.0.0',
        'endpoints': {
            'health': '/health',
            'upload_images': '/upload-images (POST)',
            'debug_routes': '/debug/routes'
        }
    }), 200


def is_valid_url(url):
    try:
        result = urlparse(url)
        return all([result.scheme, result.netloc])
    except Exception:
        return False


def download_image(url, timeout=120):
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    }
    response = requests.get(url, headers=headers, timeout=(10,timeout), stream=True)
    response.raise_for_status()

    content_type = response.headers.get('content-type', '').lower()
    if not content_type.startswith('image/'):
        raise ValueError(f"URL does not point to an image. Content-Type: {content_type}")

    return response.content, content_type


def get_file_extension(url, content_type=None):
    parsed_url = urlparse(url)
    path = parsed_url.path
    if '.' in path:
        extension = path.split('.')[-1].lower()
        if extension in ['jpg', 'jpeg', 'png', 'gif', 'webp']:
            return extension

    if content_type:
        if 'jpeg' in content_type or 'jpg' in content_type:
            return 'jpg'
        if 'png' in content_type:
            return 'png'
        if 'gif' in content_type:
            return 'gif'
        if 'webp' in content_type:
            return 'webp'

    return 'jpg'


def extract_image_urls_from_attachments(attachments):
    image_urls = []
    for attachment in attachments:
        image_url = None
        if 'photo_image' in attachment and 'uri' in attachment['photo_image']:
            image_url = attachment['photo_image']['uri']
        elif 'image' in attachment and 'uri' in attachment['image']:
            image_url = attachment['image']['uri']
        elif 'uri' in attachment:
            image_url = attachment['uri']

        if image_url and is_valid_url(image_url):
            image_urls.append(image_url)
        else:
            logger.warning(f"No valid image URL found in attachment: {attachment}")
    return image_urls


def process_listing_images(listing):
    processed_listing = listing.copy()
    all_image_urls = []

    if processed_listing.get('attachments'):
        logger.info(f"Processing attachments for listing {processed_listing.get('id', 'unknown')}")
        all_image_urls.extend(extract_image_urls_from_attachments(processed_listing['attachments']))

    image_fields = ['images', 'image_urls', 'photos', 'pictures']
    for field in image_fields:
        if processed_listing.get(field):
            images = processed_listing[field]
            if isinstance(images, str):
                images = [images]
            if isinstance(images, list):
                all_image_urls.extend([img for img in images if is_valid_url(img)])

    if not all_image_urls:
        logger.warning(f"No valid image URLs found in listing {processed_listing.get('id', 'unknown')}")
        return processed_listing

    new_image_urls = []

    for i, image_url in enumerate(all_image_urls):
        try:
            logger.info(f"Downloading image {i+1}/{len(all_image_urls)} from listing {processed_listing.get('id', 'unknown')}")
            image_data, content_type = download_image(image_url)

            listing_id = processed_listing.get('id', processed_listing.get('legacyId', str(uuid.uuid4())))
            extension = get_file_extension(image_url, content_type=content_type)
            filename = f"marketplace_images_{listing_id}_{i+1}_{uuid.uuid4().hex[:8]}.{extension}"

            firebase_url = upload_image_to_firebase(image_data, f"PipelineAPI/{filename}")
            new_image_urls.append(firebase_url)

        except Exception as e:
            logger.error(f"Failed to process image {image_url} in listing {processed_listing.get('id', 'unknown')}: {str(e)}")
            continue

    if new_image_urls:
        processed_listing['processed_images'] = new_image_urls
        logger.info(f"Added {len(new_image_urls)} processed images to listing {processed_listing.get('id', 'unknown')}")

    return processed_listing


@app.route('/upload-images', methods=['POST'])
def upload_images():
    try:
        if not request.is_json:
            return jsonify({'error': 'Request must be JSON'}), 400

        listings = request.get_json(silent=True)

        if listings is None:
            return jsonify({'error': 'Request body cannot be empty'}), 400
        if not isinstance(listings, list):
            return jsonify({'error': 'Request body must be an array of listings'}), 400
        if not listings:
            return jsonify({'error': 'Listings array cannot be empty'}), 400

        logger.info(f"Processing {len(listings)} listings")

        processed_listings = []
        successful_count = 0
        failed_count = 0
        total_images_processed = 0

        for i, listing in enumerate(listings):
            try:
                logger.info(f"Processing listing {i+1}/{len(listings)}")
                processed_listing = process_listing_images(listing)
                processed_listings.append(processed_listing)
                successful_count += 1
                if 'processed_images' in processed_listing:
                    total_images_processed += len(processed_listing['processed_images'])
            except Exception as e:
                logger.error(f"Failed to process listing {i+1}: {str(e)}")
                processed_listings.append(listing)
                failed_count += 1

        response = {
            'success': True,
            'message': f'Processed {len(listings)} listings. {successful_count} successful, {failed_count} failed. {total_images_processed} images downloaded.',
            'listings': processed_listings,
            'stats': {
                'total_listings': len(listings),
                'successful': successful_count,
                'failed': failed_count,
                'total_images_processed': total_images_processed
            }
        }

        return jsonify(response), 200

    except Exception as e:
        logger.error(f"Unexpected error in upload_images endpoint: {str(e)}")
        return jsonify({'success': False, 'error': 'Internal server error occurred while processing listings'}), 500


@app.route('/health', methods=['GET'])
def health_check():
    return jsonify({'status': 'healthy', 'message': 'Facebook Marketplace Image Refresher API is running'}), 200


@app.errorhandler(404)
def not_found(error):
    return jsonify({'error': 'Endpoint not found'}), 404


@app.errorhandler(500)
def internal_error(error):
    return jsonify({'error': 'Internal server error'}), 500



