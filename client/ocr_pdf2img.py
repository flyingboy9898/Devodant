import datetime
import os
from PIL import Image
import fitz


def pyMuPDF_fitz(pdfPath, imagePath):
    startTime_pdf2img = datetime.datetime.now()

    print(f"[P2I] ✅ Starting to convert PDF to images. Image save path：" + imagePath)
    pdfDoc = fitz.open(pdfPath)
    print(f"[P2I] ✅ Will generate {pdfDoc.page_count} images.")
    for pg in range(pdfDoc.page_count):
        page = pdfDoc[pg]
        rotate = int(0)
        zoom_x = 4
        zoom_y = 4
        mat = fitz.Matrix(zoom_x, zoom_y).prerotate(rotate)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        
        if not os.path.exists(imagePath):
            os.makedirs(imagePath)

        pix.save(imagePath + '/' + 'images_%s.png' % pg)
        img = Image.open(imagePath + '/' + 'images_%s.png' % pg)
        img.save(imagePath + '/' + 'images_%s.png' % pg, dpi=(300,300))

    endTime_pdf2img = datetime.datetime.now()
    used_time = (endTime_pdf2img - startTime_pdf2img).seconds
    print(f"[P2I] Image conversion completed. Time elapsed：{used_time} seconds.")
    return used_time


if __name__ == "__main__":
    pdfPath = input('Please input file path :\n')
    imagePath = 'img'
    pyMuPDF_fitz(pdfPath, imagePath)

