"""Synthetic-only candidate image normalization check; no application integration."""
from io import BytesIO
import warnings
from PIL import Image,ImageOps,UnidentifiedImageError

MAX_INPUT=5*1024*1024
MAX_PIXELS=16_000_000
MAX_OUTPUT=256*1024
FORMATS=('JPEG','PNG','WEBP')

def normalize(raw):
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_INPUT:
        raise ValueError('image size')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw),formats=FORMATS) as image:
                w,h=image.size
                if w<1 or h<1 or w*h>MAX_PIXELS or getattr(image,'is_animated',False) or getattr(image,'n_frames',1)!=1:
                    raise ValueError('image dimensions or frames')
                image.verify()
            with Image.open(BytesIO(raw),formats=FORMATS) as image:
                image.load()
                image=ImageOps.exif_transpose(image)
                image.thumbnail((512,512),Image.Resampling.LANCZOS)
                rgba=image.convert('RGBA')
                # Fresh canvas: no source EXIF, ICC, text chunks, or file names.
                rgb=Image.new('RGB',rgba.size,'white')
                rgb.paste(rgba,mask=rgba.getchannel('A'))
                for quality in (85,75,60,45):
                    out=BytesIO()
                    rgb.save(out,format='JPEG',quality=quality,optimize=True)
                    data=out.getvalue()
                    if len(data)<=MAX_OUTPUT: return data
        raise ValueError('output size')
    except (OSError,ValueError,SyntaxError,Image.DecompressionBombWarning,Image.DecompressionBombError) as exc:
        raise ValueError('invalid image') from exc

def verify():
    from PIL import features
    import unittest
    class Cases(unittest.TestCase):
        def test_formats_metadata_and_dimensions(self):
            for fmt in FORMATS:
                if fmt=='WEBP': self.assertTrue(features.check('webp'))
                out=BytesIO()
                image=Image.new('RGB',(800,600),'blue')
                exif=Image.Exif();exif[270]='SYNTHETIC_PRIVATE_METADATA'
                image.save(out,format=fmt,exif=exif)
                data=normalize(out.getvalue())
                self.assertLessEqual(len(data),MAX_OUTPUT)
                self.assertNotIn(b'SYNTHETIC_PRIVATE_METADATA',data)
                with Image.open(BytesIO(data)) as decoded:
                    self.assertEqual(decoded.format,'JPEG')
                    self.assertEqual(decoded.size,(512,384))
                    self.assertFalse(decoded.getexif())
        def test_reject_invalid_oversized_animation(self):
            out=BytesIO()
            Image.new('RGB',(4001,4001)).save(out,format='PNG')
            anim=BytesIO()
            Image.new('RGB',(32,32),'red').save(anim,format='WEBP',save_all=True,append_images=[Image.new('RGB',(32,32),'blue')],duration=100)
            for raw in (b'<svg xmlns="http://www.w3.org/2000/svg"></svg>',b'broken',b'x'*(MAX_INPUT+1),out.getvalue(),anim.getvalue()):
                with self.assertRaises(ValueError): normalize(raw)
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Cases))
    if not result.wasSuccessful(): raise SystemExit(1)
    print('AVATAR_NORMALIZER_SPIKE_PASS formats=3 metadata_stripped=1 dimension_limit=1 animation_rejected=1')

if __name__=='__main__': verify()
