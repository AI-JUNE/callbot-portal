s = "질문,답변\r\n환불 기간,받은 날부터 7일 안에 신청할 수 있습니다.\r\n똠방각하 뷁,확장 한글 쀏\r\n"
print("cp949", s.encode("cp949").hex())
print("utf16", s.encode("utf-16").hex())
