#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(tag = "type", rename_all = "lowercase")]
pub enum Question {
    Predicate {
        instructions: String,
        #[serde(skip_serializing_if = "Option::is_none")]
        name: Option<String>,
    },
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
pub struct RequestBody {
    pub model: String,
    pub input: String,
    pub questions: Vec<Question>,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(tag = "type", rename_all = "lowercase")]
pub enum Answer {
    Predicate {
        probability: f64,
        name: Option<String>,
    },
    Refusal {
        name: Option<String>,
    },
    #[serde(other)]
    Other,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
pub struct ResponseBody {
    pub answers: Vec<Answer>,
    pub model: String,
}
