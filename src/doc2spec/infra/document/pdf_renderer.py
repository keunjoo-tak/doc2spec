from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2 as pdfium


class PdfPageRenderer:
    """PDF 페이지를 이미지로 렌더링한다."""

    def render_to_png_paths(self, pdf_path: str, scale: float = 2.0) -> tuple[TemporaryDirectory, list[str]]:
        """PDF 각 페이지를 PNG로 저장하고 임시 디렉터리와 경로 목록을 반환한다."""
        path = Path(pdf_path)
        temp_dir = TemporaryDirectory(prefix="doc2spec_pdf_")
        document = pdfium.PdfDocument(str(path))
        image_paths: list[str] = []
        try:
            for index in range(len(document)):
                page = document[index]
                bitmap = page.render(scale=scale)
                image = bitmap.to_pil()
                image_path = Path(temp_dir.name) / f"{path.stem}_page_{index + 1}.png"
                image.save(image_path)
                image_paths.append(str(image_path))
        finally:
            document.close()
        return temp_dir, image_paths

