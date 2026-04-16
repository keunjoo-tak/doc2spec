# 1차 Type Identification 단계 Response Schema
{
  "type": "OBJECT",
  "properties": {
    "ClassType": {
      "type": "STRING"
    },
    "ClassTypeValue": {
      "type": "STRING"
    },
    "TypeComponents": {
      "type": "ARRAY",
      "items": {
        "type": "OBJECT",
        "properties": {
          "ComponentName": {
            "type": "STRING"
          },
          "ComponentValue": {
            "anyOf": [
              { "type": "STRING" },
              { "type": "NUMBER" },
              { "type": "BOOLEAN" }
            ]
          }
        },
        "required": ["ComponentName", "ComponentValue"]
      }
    },
    "Evidence": {
      "type": "ARRAY",
      "items": {
        "type": "OBJECT",
        "properties": {
          "DocTitle": {
            "type": "STRING"
          },
          "PageNum": {
            "type": "STRING"
          },
          "Snippets": {
            "type": "STRING"
          }
        },
        "required": ["DocTitle", "PageNum", "Snippets"]
      }
    }
  },
  "required": ["ClassType", "ClassTypeValue", "TypeComponents", "Evidence"]
}

# 필드정의
## ClassType
설명: 현재 문서에서 판별하려는 설계 분류 기준의 유형 이름
의미: “무엇을 기준으로 타입을 나누는지”를 정의하는 최상위 분류 축
예시:
"SwitchgearType"
"EquipmentType"
"MotorSpecType"
비고: 부서/도메인별로 다르며, Canonical Dictionary에서 관리되는 값
## ClassTypeValue
설명: 문서에서 실제로 식별된 구체적인 타입 값
의미: 해당 문서에서 적용되는 실제 설계 분류 타입
예시:
"380 kV GIS"
"Motor 200kW 6.6kV 60Hz"
비고:
사람이 읽을 수 있는 식별 라벨 역할
이후 extraction 단계의 기준 key로 사용됨
## TypeComponents
설명: ClassTypeValue를 구성하는 세부 속성들의 집합
의미: 타입을 구성하는 구조적 요소 (disambiguation 요소)
예시 : 고압차단기 SwitchgearType의 경우 "Nominal System Voltage", "Switchgear Type"(SwitchgearType: The standard field name for the combination of Nominal System Voltage and Switchgear Type), 회전기설계부 EquipmentType의 경우 "전동기","발전기","교류발전기" 구분되며 disambiguation은 프롬프트에 명시되어 있음. 
형태: 배열 (복수 가능)
## ComponentName
설명: 타입을 구성하는 개별 속성의 이름
의미: 타입을 구분하는 기준 요소
예시:
"Voltage"
"SwitchgearType"
"RatedOutput"
"Frequency"
"Pole"
비고: Canonical key로 정규화 가능
## ComponentValue
설명: 해당 ComponentName에 대응되는 값
의미: 실제 문서에서 추출된 속성 값
타입:
string
number
boolean
enum (논리적으로)
예시:
"380 kV"
"GIS"
200
"60Hz"
비고:
Enum으로 관리될 수도 있고 raw string일 수도 있음
normalization 대상
## Evidence(Type Identification)
설명: 타입 판별의 근거가 되는 문서 정보
의미: 왜 이 ClassTypeValue로 판단했는지에 대한 출처
형태: 배열 (복수 근거 허용)
## DocTitle
설명: 근거가 된 문서의 제목
예시:
"Project Specification"
"Motor Data Sheet"
## PageNum
설명: 근거가 위치한 페이지 번호
형식: string (범위 포함 가능)
예시:
"3"
"12-13"
## Snippets
설명: 실제로 판단 근거가 된 원문 텍스트 일부. 200자 넘으면 '...'으로 표기
의미: LLM 판단의 직접 근거
예시:
"380 kV GIS shall be used..."
"Rated output: 200kW, Voltage: 6.6kV"



# 2차 Extraction Spec Value 단계 Response Schema
{
  "type": "OBJECT",
  "properties": {
    "ClassTypeValue": {
      "type": "STRING"
    },
    "Category": {
      "type": "STRING"
    },
    "SpecCode": {
      "type": "STRING"
    },
    "SpecName": {
      "type": "STRING"
    },
    "SpecValue": {
      "type": "STRING"
    },
    "Unit": {
      "type": "STRING"
    },
    "Evidence": {
      "type": "ARRAY",
      "items": {
        "type": "OBJECT",
        "properties": {
          "DocTitle": {
            "type": "STRING"
          },
          "PageNum": {
            "type": "STRING"
          },
          "Snippets": {
            "type": "STRING"
          }
        },
        "required": ["DocTitle", "PageNum", "Snippets"]
      }
    },
    "Status": {
      "type": "STRING",
      "enum": ["Found", "Not Found", "Ambiguous", "Conflict"]
    }
  },
  "required": [
    "ClassTypeValue",
    "SpecCode",
    "SpecName",
    "SpecValue",
    "Unit",
    "Evidence",
    "Status"
  ]
}

# 필드 정의
## ClassTypeValue
설명: 해당 spec 항목이 속하는 타입
의미: 어떤 타입에 대한 스펙인지 식별
예시:
"380 kV GIS"
"Motor 200kW 6.6kV"
비고:
Type Identification 결과와 반드시 연결됨 (join key)
## Category (Optional)
설명: 해당 스펙 항목이 속하는 상위 분류
의미: 항목 그룹화 및 탐색/필터링 용도
예시:
"General Requirements"
"Electrical"
"Mechanical"
비고:
문서에 없는 경우 생략 가능
UI/검색 최적화 용도
## SpecCode
설명: 스펙 항목의 고유 식별 코드
의미: 항목을 시스템적으로 식별하기 위한 ID
예시:
"A-1"
"DG3_1"
비고:
Canonical Field Dictionary의 key 역할
## SpecName
설명: 스펙 항목의 표준 이름
의미: 사람이 이해할 수 있는 항목명
예시:
"Applicable International Standards"
"Output_kW"
비고:
언어 중립적 표준명 사용 권장
## SpecValue
설명: 문서에서 추출된 해당 스펙의 값
의미: 실제 요구사항 또는 사양 값
예시:
"IEC"
"200"
"Squirrel Cage"
비고:
원문 기반 값 (raw or partially normalized)
## Unit
설명: SpecValue의 단위
의미: 수치값 해석을 위한 단위 정보
예시:
"kW"
"kV"
"Hz"
비고:
값이 단위 없는 경우 빈 문자열 허용
## Evidence(Extraction)
설명: 해당 SpecValue 추출의 근거
의미: 값의 출처 및 검증 가능성 확보
형태: 배열
## DocTitle
설명: 근거가 위치한 문서/섹션 제목
## PageNum
설명: 근거가 위치한 페이지
## Snippets
설명: 실제 값이 포함된 원문 텍스트
예시:
"Rated output: 200 kW"
"IEC 62271 shall apply"
## Status
설명: 해당 스펙 항목의 추출 결과 상태
의미: 값의 신뢰성과 존재 여부를 나타내는 상태값
상태 값 정의 : 
Found : 문서에서 명확하게 값이 확인됨
Not Found : 문서에서 해당 항목이 발견되지 않음
Ambiguous : 값이 존재하지만 해석이 불명확하거나 여러 후보 존재
Conflict : 상충되는 값이 동시에 존재


# 공통 프로세스
LLM